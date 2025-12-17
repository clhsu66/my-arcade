# Pac-Man — Classic-Style (Arcade 3.3.2)
# Changes:
# - BLINKY_START moved to a clear corridor (14,14) so he always joins the chase.
# - If a non-eyes ghost has no legal move due to house-avoidance, it retries without
#   avoidance for that step (prevents deadlocks near the door alcove).
from __future__ import annotations
import math, random, time, tempfile, wave
from array import array
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Tuple
import arcade

# ---------------- Configuration ----------------
SCREEN_WIDTH, SCREEN_HEIGHT = 900, 900
SCREEN_TITLE = "Pac-Man — Classic-Style (Arcade)"

TILE = 24
GRID_W, GRID_H = 28, 31
MAZE_W, MAZE_H = GRID_W * TILE, GRID_H * TILE
OFFSET_X = (SCREEN_WIDTH - MAZE_W) // 2
OFFSET_Y = (SCREEN_HEIGHT - MAZE_H) // 2

SPEED_PAC      = 6.0
SPEED_GHOST    = 5.6
SPEED_FRIGHT   = 3.8

PELLET_SCORE   = 10
POWER_SCORE    = 50
GHOST_SCORE    = 200
EXTRA_LIFE_AT  = 10000

FRIGHT_TIME    = 6.0
FIXED_DT       = 1/120
MAX_ACCUM      = 0.25

SCATTER_CHASE = [
    (7, 'scatter'), (20, 'chase'),
    (7, 'scatter'), (20, 'chase'),
    (5, 'scatter'), (20, 'chase'),
    (5, 'scatter'), (9999, 'chase'),
]

COL_WALL = arcade.color.DARK_BLUE
COL_BG   = (0, 0, 0)
COL_PEL  = arcade.color.CANARY_YELLOW
COL_PWR  = arcade.color.CHROME_YELLOW
COL_PAC  = arcade.color.YELLOW
COL_EYES = arcade.color.WHITE
COL_FR   = arcade.color.BLUE
COL_FRFX = arcade.color.WHITE
COLS_GHOST = {
    'blinky': arcade.color.RED,
    'pinky' : arcade.color.PERSIAN_PINK,
    'inky'  : arcade.color.ELECTRIC_CYAN,
    'clyde' : arcade.color.ORANGE,
}

# Directions
DIRS = {'UP':(0,-1),'DOWN':(0,1),'LEFT':(-1,0),'RIGHT':(1,0),'NONE':(0,0)}
OPP  = {'UP':'DOWN','DOWN':'UP','LEFT':'RIGHT','RIGHT':'LEFT','NONE':'NONE'}

# ---------------- Maze ----------------
MAZE = [
"XXXXXXXXXXXXXXXXXXXXXXXXXXXX",
"X............XX............X",
"X.XXXX.XXXXX.XX.XXXXX.XXXX.X",
"XoXXXX.XXXXX.XX.XXXXX.XXXXoX",
"X.XXXX.XXXXX.XX.XXXXX.XXXX.X",
"X..........................X",
"X.XXXX.XX.XXXXXXXX.XX.XXXX.X",
"X.XXXX.XX.XXXXXXXX.XX.XXXX.X",
"X......XX....XX....XX......X",
"XXXXXX.XXXXX XX XXXXX.XXXXXX",
"     X.XXXXX XX XXXXX.X     ",
"     X.XX          XX.X     ",
"     X.XX XXXHHXXX XX.X     ",
"XXXXXX.XX X------X XX.XXXXXX",
"      .   X HHHH X   .      ",
"XXXXXX.XX X------X XX.XXXXXX",
"     X.XX XXXHHXXX XX.X     ",
"     X.XX          XX.X     ",
"     X.XXXXX XX XXXXX.X     ",
"XXXXXX.XXXXX XX XXXXX.XXXXXX",
"X............XX............X",
"X.XXXX.XXXXX.XX.XXXXX.XXXX.X",
"Xo...X................X...oX",
"XXXX.X.XX.XXXXXXXX.XX.X.XXXX",
"X......XX....XX....XX......X",
"X.XXXXXXXXXX.XX.XXXXXXXXXX.X",
"X.XXXXXXXXXX.XX.XXXXXXXXXX.X",
"X..........................X",
"XXXXXXXXXXXXXXXXXXXXXXXXXXXX",
"                            ",
"                            ",
]

HOUSE_DOOR   = (13, 17)
HOUSE_BELOW  = (13, 18)
PAC_START    = (14, 23)

# Blinky now spawns in clear corridor (works on this ASCII map)
BLINKY_START = (14, 14)
PINKY_START  = (13, 17)
INKY_START   = (14, 17)
CLYDE_START  = (15, 17)

# Tunnel rows auto-detected
TUNNEL_ROWS = {i for i,row in enumerate(MAZE) if (row[0]==' ' or row[-1]==' ')}
# Tiles considered "inside" the house (including door)
HOUSE_TILES = {(x,y) for y,row in enumerate(MAZE) for x,ch in enumerate(row) if ch in ('H','-')}

# ---------------- Utilities ----------------
def tile_to_pix(tx:int, ty:int)->Tuple[float,float]:
    return OFFSET_X + tx*TILE + TILE/2, OFFSET_Y + (GRID_H-1-ty)*TILE + TILE/2

def pix_to_tile(x:float, y:float)->Tuple[int,int]:
    tx = int((x - OFFSET_X)//TILE)
    ty = GRID_H - 1 - int((y - OFFSET_Y)//TILE)
    return tx, ty

def in_bounds(tx:int,ty:int)->bool: return 0<=tx<GRID_W and 0<=ty<GRID_H
def is_wall(tx:int,ty:int)->bool:
    if not in_bounds(tx,ty): return True
    return MAZE[ty][tx]=='X'
def is_door(tx:int,ty:int)->bool:
    return in_bounds(tx,ty) and MAZE[ty][tx]=='-'
def is_corridor(tx:int,ty:int)->bool:
    return in_bounds(tx,ty) and (not is_wall(tx,ty)) and (not is_door(tx,ty))

def nearest_corridor(tx:int,ty:int,max_r:int=8)->Tuple[int,int]:
    if is_corridor(tx,ty): return tx,ty
    for r in range(1, max_r+1):
        for dx in range(-r, r+1):
            for dy in range(-r, r+1):
                nx, ny = tx+dx, ty+dy
                if is_corridor(nx,ny): return nx,ny
    return 14, 23

# Ghost neighbors (no tunnel wrap; optionally avoid house tiles)
def neighbors(tx:int,ty:int, *, avoid_house:bool)->List[Tuple[int,int,str]]:
    res=[]
    for name,(dx,dy) in DIRS.items():
        if name=='NONE': continue
        nx,ny=tx+dx,ty+dy
        if in_bounds(nx,ny) and not is_wall(nx,ny):
            if avoid_house and (nx,ny) in HOUSE_TILES:
                continue
            res.append((nx,ny,name))
    return res

def bfs_distance_map(start:Tuple[int,int], *, avoid_house:bool=False):
    INF=10**9
    dist=[[INF]*GRID_W for _ in range(GRID_H)]
    sx,sy=start
    if not in_bounds(sx,sy): return dist
    dq:Deque[Tuple[int,int]]=deque()
    dist[sy][sx]=0; dq.append((sx,sy))
    while dq:
        x,y=dq.popleft()
        for nx,ny,_ in neighbors(x,y, avoid_house=avoid_house):
            if dist[ny][nx]==INF:
                dist[ny][nx]=dist[y][x]+1; dq.append((nx,ny))
    return dist

# ---------------- Sound ----------------
class SoundBank:
    def __init__(self):
        self.muted=False
        self.sounds: Dict[str, arcade.Sound] = {}
        try:
            self._add('pellet',880,0.03,0.22)
            self._add('power',440,0.08,0.25)
            self._add('eatghost',1760,0.09,0.25)
            self._add('death',110,0.35,0.30)
            self._add('extralife',1320,0.18,0.25)
        except Exception:
            self.muted=True
            self.sounds.clear()
    @staticmethod
    def _make_square(freq:float,duration:float,volume:float=0.3,sr:int=44100)->str:
        n=int(sr*duration); amp=int(32767*max(0,min(1,volume)))
        buf=array('h'); inc=2*math.pi*freq/sr; ph=0.0
        for _ in range(n):
            buf.append(amp if math.sin(ph)>=0 else -amp); ph+=inc
        f=tempfile.NamedTemporaryFile(delete=False,suffix=".wav"); f.close()
        with wave.open(f.name,'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(buf.tobytes())
        return f.name
    def _add(self,key,freq,dur,vol):
        try:
            path=self._make_square(freq,dur,vol)
            self.sounds[key]=arcade.Sound(path,streaming=False)
        except Exception:
            self.muted=True
    def play(self,key,volume=0.18):
        if self.muted: return
        s=self.sounds.get(key)
        if s:
            try: arcade.play_sound(s,volume=volume)
            except Exception: self.muted=True

# ---------------- Core movement helpers ----------------
def next_tile(tx:int,ty:int,dir_name:str)->Tuple[int,int]:
    dx,dy = DIRS[dir_name]
    return tx+dx, ty+dy

def move_towards(x:float,y:float,gx:float,gy:float,d:float)->Tuple[float,float,float]:
    vx,vy = gx-x, gy-y
    dist = math.hypot(vx,vy)
    if dist <= 1e-6:
        return gx,gy,d
    step = min(d, dist)
    x += vx/dist * step
    y += vy/dist * step
    return x,y,d-step

# ---------------- Entities ----------------
@dataclass
class Actor:
    x:float; y:float; dir:str; speed_tps:float
    gx:float = 0.0; gy:float = 0.0
    def tile(self)->Tuple[int,int]: return pix_to_tile(self.x,self.y)
    def at_center(self)->bool:
        cx,cy = tile_to_pix(*self.tile()); return abs(self.x-cx)<=0.5 and abs(self.y-cy)<=0.5
    def snap_center(self): self.x,self.y = tile_to_pix(*self.tile())
    def set_goal_to_next_center(self, allow_door:bool)->bool:
        tx,ty = self.tile()
        nx,ny = next_tile(tx,ty,self.dir)
        if not in_bounds(nx,ny): return False
        if is_wall(nx,ny): return False
        if not allow_door and is_door(nx,ny): return False
        self.gx,self.gy = tile_to_pix(nx,ny); return True

@dataclass
class Pacman(Actor):
    queued:str='NONE'
    mouth:float=0.0

    def _maybe_wrap(self):
        tx,ty = self.tile()
        if ty in TUNNEL_ROWS and self.at_center():
            if self.dir=='LEFT' and tx==0:
                self.x,self.y = tile_to_pix(GRID_W-1, ty)
            elif self.dir=='RIGHT' and tx==GRID_W-1:
                self.x,self.y = tile_to_pix(0, ty)

    def update(self, dt:float):
        dist_left = self.speed_tps*TILE*dt
        while dist_left > 0.0:
            self._maybe_wrap()
            if self.at_center():
                self.snap_center()
                tx,ty = self.tile()
                if self.queued!='NONE':
                    qnx,qny = next_tile(tx,ty,self.queued)
                    if (in_bounds(qnx,qny) and not is_wall(qnx,qny) and not is_door(qnx,qny)) \
                       or (ty in TUNNEL_ROWS and ((self.queued=='LEFT' and tx==0) or (self.queued=='RIGHT' and tx==GRID_W-1))):
                        self.dir = self.queued; self.queued='NONE'
                self._maybe_wrap()
                if not self.set_goal_to_next_center(allow_door=False): break
            self.x,self.y,dist_left = move_towards(self.x,self.y,self.gx,self.gy,dist_left)
        self.mouth += dt

    def draw(self):
        r=TILE*0.45
        arcade.draw_circle_filled(self.x,self.y,r,COL_PAC)
        open_amt = 0.25 + 0.20*(math.sin(self.mouth*10)*0.5+0.5)
        dx,dy = DIRS[self.dir] if self.dir!='NONE' else (1,0)
        px,py = -dy, dx
        tip_x = self.x + dx*r; tip_y = self.y + dy*r
        lx = self.x + px*(r*open_amt); ly = self.y + py*(r*open_amt)
        rx = self.x - px*(r*open_amt); ry = self.y - py*(r*open_amt)
        arcade.draw_polygon_filled([(self.x,self.y),(lx,ly),(tip_x,tip_y),(rx,ry)], COL_BG)

@dataclass
class Ghost(Actor):
    name:str='blinky'
    mode:str='scatter'     # scatter/chase/fright/eyes
    home:Tuple[int,int]=(0,0)
    frightened:float=0.0
    locked:bool=False
    # watchdog for eyes -> house
    last_house_dist:float = field(default=1e9)
    stuck_time:float = field(default=0.0)

    def speed(self)->float: return SPEED_FRIGHT if self.mode=='fright' else self.speed_tps

    def update(self, dt:float, game:'PacmanGame'):
        if self.locked: return

        if self.mode=='fright':
            self.frightened -= dt
            if self.frightened <= 0:
                self.mode = 'chase' if game.phase=='chase' else 'scatter'
                self.frightened = 0.0

        hx,hy = tile_to_pix(*HOUSE_BELOW)
        house_dist = math.hypot(self.x-hx, self.y-hy)

        dist_left = self.speed()*TILE*dt
        while dist_left > 0.0:
            if self.at_center():
                self.snap_center()
                tx,ty = self.tile()

                if self.mode=='eyes':
                    if (tx,ty) in HOUSE_TILES or house_dist <= TILE*0.3:
                        self.x,self.y = tile_to_pix(*HOUSE_BELOW)
                        self.mode = 'scatter' if game.phase=='scatter' else 'chase'
                        self.dir = 'UP'
                        self.set_goal_to_next_center(allow_door=True)
                        self.last_house_dist = 1e9
                        self.stuck_time = 0.0
                    else:
                        self.dir = self.choose_dir_to(game, HOUSE_BELOW, avoid_house=False)
                        self.set_goal_to_next_center(allow_door=True)
                else:
                    # If we ever happen to be inside the house (e.g., just released), force exit
                    if (tx,ty) in HOUSE_TILES:
                        self.dir = self.choose_dir_to(game, (HOUSE_DOOR[0], HOUSE_DOOR[1]-1), avoid_house=False)
                        self.set_goal_to_next_center(allow_door=True)
                    else:
                        self.dir = self.choose_dir(game)
                        # If house-avoid leaves no options (rare alcove), retry without avoiding
                        if not self.set_goal_to_next_center(allow_door=True):
                            # temporarily allow house when pathfinding to escape
                            self.dir = self.choose_dir_to(game, game.ghost_target(self), avoid_house=False)
                            self.set_goal_to_next_center(allow_door=True)
            self.x,self.y,dist_left = move_towards(self.x,self.y,self.gx,self.gy,dist_left)

        if self.mode=='eyes':
            if house_dist > self.last_house_dist - 0.5:
                self.stuck_time += dt
            else:
                self.stuck_time = 0.0
            self.last_house_dist = house_dist
            if self.stuck_time > 1.2:
                self.x,self.y = tile_to_pix(*HOUSE_BELOW)
                self.mode = 'scatter' if game.phase=='scatter' else 'chase'
                self.dir = 'UP'
                self.set_goal_to_next_center(allow_door=True)
                self.last_house_dist = 1e9
                self.stuck_time = 0.0

    def choose_dir_to(self, game:'PacmanGame', target:Tuple[int,int], *, avoid_house:bool)->str:
        tx,ty=self.tile()
        opts=[]
        for nx,ny,dn in neighbors(tx,ty, avoid_house=avoid_house):
            opts.append((nx,ny,dn))
        if not opts: return OPP.get(self.dir,'NONE')
        dist = game.get_distmap(target, avoid_house=avoid_house)
        best = min(opts, key=lambda o: dist[o[1]][o[0]])
        return best[2]

    def choose_dir(self, game:'PacmanGame')->str:
        tx,ty=self.tile()
        opts=[]
        for nx,ny,dn in neighbors(tx,ty, avoid_house=True):
            if dn==OPP.get(self.dir) and self.mode not in ('fright','eyes'): continue
            opts.append((nx,ny,dn))
        if not opts:
            # emergency fallback (should be extremely rare)
            for nx,ny,dn in neighbors(tx,ty, avoid_house=False):
                opts.append((nx,ny,dn))
            if not opts: return OPP.get(self.dir,'NONE')
        if self.mode=='fright': return random.choice(opts)[2]
        if game.phase=='scatter' and self.mode!='chase': target = self.home
        else: target = game.ghost_target(self)
        dist = game.get_distmap(target, avoid_house=True)
        best = min(opts, key=lambda o: dist[o[1]][o[0]])
        return best[2]

    def draw(self):
        if self.mode=='eyes':
            arcade.draw_circle_filled(self.x-5,self.y+2,3.5,COL_EYES)
            arcade.draw_circle_filled(self.x+5,self.y+2,3.5,COL_EYES); return
        color = COLS_GHOST.get(self.name,arcade.color.WHITE)
        if self.mode=='fright':
            color = COL_FRFX if (self.frightened<2.0 and int(self.frightened*6)%2==0) else COL_FR
        w,h=TILE*0.9,TILE*0.9
        arcade.draw_ellipse_filled(self.x,self.y,w,h,color)
        for i in range(-2,3): arcade.draw_circle_filled(self.x+i*(w/6),self.y-h/2+4,4,color)
        arcade.draw_circle_filled(self.x-5,self.y+4,4,COL_EYES)
        arcade.draw_circle_filled(self.x+5,self.y+4,4,COL_EYES)

# ---------------- Game ----------------
class PacmanGame(arcade.Window):
    def __init__(self):
        super().__init__(SCREEN_WIDTH, SCREEN_HEIGHT, SCREEN_TITLE)
        arcade.set_background_color(COL_BG)
        self.sfx = SoundBank()

        self.wall_segments: List[Tuple[Tuple[float,float],Tuple[float,float]]] = []
        self._build_wall_segments()

        self.dist_cache: Dict[Tuple[int,int], List[List[int]]] = {}
        self.sim_accum = 0.0

        self.waiting = True
        self.init_game()

    def _build_wall_segments(self):
        self.wall_segments.clear()
        for y,row in enumerate(MAZE):
            for x,ch in enumerate(row):
                if ch!='X': continue
                cx,cy=tile_to_pix(x,y)
                l,r = cx - TILE/2, cx + TILE/2
                b,t = cy - TILE/2, cy + TILE/2
                if not is_wall(x,y-1): self.wall_segments.append(((l,t),(r,t)))
                if not is_wall(x,y+1): self.wall_segments.append(((l,b),(r,b)))
                if not is_wall(x-1,y): self.wall_segments.append(((l,b),(l,t)))
                if not is_wall(x+1,y): self.wall_segments.append(((r,b),(r,t)))

    def init_game(self):
        self.pellets=set(); self.power=set()
        for y,row in enumerate(MAZE):
            for x,ch in enumerate(row):
                if ch=='.': self.pellets.add((x,y))
                elif ch=='o': self.power.add((x,y))

        psx, psy = nearest_corridor(*PAC_START)
        self.pac = Pacman(*tile_to_pix(psx,psy), dir='LEFT', speed_tps=SPEED_PAC)
        self.pac.set_goal_to_next_center(allow_door=False)

        self.ghosts: List[Ghost] = [
            Ghost(*tile_to_pix(*BLINKY_START), dir='LEFT',  speed_tps=SPEED_GHOST, name='blinky', home=(GRID_W-3,1),  locked=False),
            Ghost(*tile_to_pix(*PINKY_START),  dir='DOWN',  speed_tps=SPEED_GHOST, name='pinky',  home=(2,1),         locked=True),
            Ghost(*tile_to_pix(*INKY_START),   dir='UP',    speed_tps=SPEED_GHOST, name='inky',   home=(GRID_W-3,GRID_H-3), locked=True),
            Ghost(*tile_to_pix(*CLYDE_START),  dir='UP',    speed_tps=SPEED_GHOST, name='clyde',  home=(2,GRID_H-3), locked=True),
        ]
        for g in self.ghosts:
            g.set_goal_to_next_center(allow_door=True)

        self.phase_idx=0; self.phase_time=SCATTER_CHASE[0][0]; self.phase=SCATTER_CHASE[0][1]
        self.release_times: Dict[str, float] = {}

        self.score=0; self.lives=3; self.level=1; self.next_extra=EXTRA_LIFE_AT
        self.game_over=False
        self.respawn_until=0.0

        self.hud_score = arcade.Text("SCORE: 0", 20, SCREEN_HEIGHT-30, arcade.color.AMAZON, 16)
        self.hud_lives = arcade.Text("LIVES: 3", 20, SCREEN_HEIGHT-52, arcade.color.AMAZON, 16)
        self.hud_level = arcade.Text("LEVEL: 1", SCREEN_WIDTH-140, SCREEN_HEIGHT-30, arcade.color.AMAZON, 16)

        self.dist_cache.clear()
        self.sim_accum = 0.0
        self.waiting = True

    # -------- Fixed timestep --------
    def on_update(self, dt: float):
        self.sim_accum = min(self.sim_accum + dt, MAX_ACCUM)
        while self.sim_accum >= FIXED_DT:
            self._sim_step(FIXED_DT)
            self.sim_accum -= FIXED_DT

    def _sim_step(self, dt: float):
        now = time.perf_counter()
        if self.game_over or self.waiting or now < self.respawn_until:
            return

        # phase schedule
        self.phase_time -= dt
        if self.phase_time <= 0:
            self.phase_idx = min(self.phase_idx+1, len(SCATTER_CHASE)-1)
            self.phase_time = SCATTER_CHASE[self.phase_idx][0]
            self.phase = SCATTER_CHASE[self.phase_idx][1]
            for g in self.ghosts:
                g.dir = OPP.get(g.dir, g.dir)
                g.set_goal_to_next_center(allow_door=True)

        # releases
        for g in self.ghosts:
            if g.locked and g.name in self.release_times and now >= self.release_times[g.name]:
                g.locked = False
                g.x, g.y = tile_to_pix(*HOUSE_BELOW)
                g.dir = 'UP'
                g.set_goal_to_next_center(allow_door=True)

        # pac
        self.pac.update(dt)

        # pellets/power
        t = self.pac.tile()
        if t in self.pellets:
            self.pellets.remove(t); self.score += PELLET_SCORE; self.sfx.play('pellet')
        elif t in self.power:
            self.power.remove(t); self.score += POWER_SCORE
            for g in self.ghosts:
                if g.mode != 'eyes':
                    g.mode = 'fright'; g.frightened = FRIGHT_TIME
                    g.dir = OPP.get(g.dir, g.dir); g.set_goal_to_next_center(allow_door=True)
            self.sfx.play('power'); self.dist_cache.clear()

        # ghosts
        for g in self.ghosts: g.update(dt, self)

        # collisions
        for g in self.ghosts:
            if (self.pac.x-g.x)**2 + (self.pac.y-g.y)**2 <= (TILE*0.5)**2:
                if g.mode=='fright':
                    g.mode='eyes'; self.score += GHOST_SCORE; self.sfx.play('eatghost')
                    g.set_goal_to_next_center(allow_door=True)
                elif g.mode!='eyes':
                    self._lose_life(); return

        # win
        if not self.pellets and not self.power:
            self.level += 1
            self.init_game()

        # extra life
        if self.score >= self.next_extra:
            self.lives += 1; self.next_extra += EXTRA_LIFE_AT; self.sfx.play('extralife')

        # HUD
        self.hud_score.text = f"SCORE: {self.score}"
        self.hud_lives.text = f"LIVES: {self.lives}"
        self.hud_level.text = f"LEVEL: {self.level}"

    # -------- Helpers --------
    def get_distmap(self, target:Tuple[int,int], *, avoid_house:bool=False):
        key=(target,avoid_house)
        if key not in self.dist_cache:
            self.dist_cache[key] = bfs_distance_map(target, avoid_house=avoid_house)
        return self.dist_cache[key]

    def ghost_target(self, g: Ghost)->Tuple[int,int]:
        px,py = self.pac.tile()
        pdx,pdy = DIRS[self.pac.dir]
        if g.name=='blinky': return (px,py)
        if g.name=='pinky' : return (px+4*pdx, py+4*pdy)
        if g.name=='inky'  :
            bl = next((gg for gg in self.ghosts if gg.name=='blinky'), None)
            bl_t = (GRID_W//2, GRID_H//2) if bl is None else bl.tile()
            two = (px+2*pdx, py+2*pdy)
            vx,vy = two[0]-bl_t[0], two[1]-bl_t[1]
            return (two[0]+vx, two[1]+vy)
        if g.name=='clyde':
            gx,gy = g.tile()
            return (px,py) if (gx-px)**2 + (gy-py)**2 >= 64 else g.home
        return (px,py)

    def _lose_life(self):
        self.lives -= 1; self.sfx.play('death')
        if self.lives < 0:
            self.game_over = True; return
        psx,psy = nearest_corridor(*PAC_START)
        self.pac.x,self.pac.y = tile_to_pix(psx,psy); self.pac.dir='LEFT'; self.pac.queued='NONE'
        self.pac.set_goal_to_next_center(allow_door=False)
        for g,start in zip(self.ghosts,[BLINKY_START,PINKY_START,INKY_START,CLYDE_START]):
            g.x,g.y = tile_to_pix(*start); g.dir='LEFT'; g.mode='scatter'; g.frightened=0.0
            g.locked = (g.name!='blinky'); g.set_goal_to_next_center(allow_door=True)
            g.last_house_dist = 1e9; g.stuck_time = 0.0
        self.phase_idx=0; self.phase_time=SCATTER_CHASE[0][0]; self.phase=SCATTER_CHASE[0][1]
        self.respawn_until = time.perf_counter() + 0.8
        self.dist_cache.clear()
        self.waiting = True
        self.release_times = {}

    # -------- Draw --------
    def on_draw(self):
        self.clear()
        for (x1,y1),(x2,y2) in self.wall_segments:
            arcade.draw_line(x1,y1,x2,y2,COL_WALL,2)
        for (x,y) in self.pellets:
            cx,cy=tile_to_pix(x,y); arcade.draw_circle_filled(cx,cy,3,COL_PEL)
        for (x,y) in self.power:
            cx,cy=tile_to_pix(x,y); arcade.draw_circle_filled(cx,cy,6,COL_PWR)
        self.pac.draw()
        for g in self.ghosts: g.draw()
        self.hud_score.draw(); self.hud_lives.draw(); self.hud_level.draw()
        if self.game_over:
            arcade.draw_text("GAME OVER — Press R", SCREEN_WIDTH/2, SCREEN_HEIGHT/2,
                             arcade.color.WHITE, 28, anchor_x='center')
        elif self.waiting:
            arcade.draw_text("PRESS SPACE TO START", SCREEN_WIDTH/2, SCREEN_HEIGHT/2,
                             arcade.color.YELLOW, 24, anchor_x='center')
        elif time.perf_counter() < getattr(self, 'respawn_until', 0.0):
            arcade.draw_text("READY!", SCREEN_WIDTH/2, SCREEN_HEIGHT/2,
                             arcade.color.YELLOW, 24, anchor_x='center')

    # -------- Input --------
    def on_key_press(self, key:int, mod:int):
        if key==arcade.key.ESCAPE: arcade.exit()
        if key==arcade.key.R and self.game_over:
            self.init_game(); return
        if key==arcade.key.SPACE and self.waiting:
            self.waiting = False
            now = time.perf_counter()
            self.release_times={'pinky':now+2.0,'inky':now+5.0,'clyde':now+8.0}
            return
        d=None
        if key==arcade.key.UP:    d='UP'
        elif key==arcade.key.DOWN:d='DOWN'
        elif key==arcade.key.LEFT:d='LEFT'
        elif key==arcade.key.RIGHT:d='RIGHT'
        if d:
            if OPP.get(d)==self.pac.dir: self.pac.dir=d
            else: self.pac.queued=d

if __name__ == "__main__":
    PacmanGame().run()