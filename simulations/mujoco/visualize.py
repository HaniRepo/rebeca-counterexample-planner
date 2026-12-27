"""Video drawn from real MuJoCo qpos traces (or explicitly labeled analytical storyboard)."""
from __future__ import annotations
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import math
import shutil
import subprocess
import time

W,H=920,590
GRID_X,GRID_Y,CELL_PX=48,74,85
BACKGROUND='#f7f9fd'
INK='#172b44'
SUB='#53667e'


def font(size,bold=False):
    p='/usr/share/fonts/truetype/dejavu/' + ('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')
    try:
        return ImageFont.truetype(p,size)
    except OSError:
        return ImageFont.load_default()


def draw_round(d,xy,fill,outline=None,radius=14,width=2):
    d.rounded_rectangle(xy,radius=radius,fill=fill,outline=outline,width=width)


def frame(row,plan,case,proof_label:str, preview:bool=False):
    im=Image.new('RGB',(W,H),BACKGROUND)
    d=ImageDraw.Draw(im)
    draw_round(d,(20,17,900,570),'#ffffff','#dee5ee',radius=14)
    d.text((43,27),'TIMED REBECA  +  PHYSICS EXECUTION',fill=INK,font=font(20,True))
    d.text((44,54),'Formal checker selects route and waits  |  simulator follows the plan',fill=SUB,font=font(13))
    n=case['grid_size']
    # Grid
    for y in range(n):
        for x in range(n):
            X=GRID_X+x*CELL_PX; Y=GRID_Y+y*CELL_PX
            hazard_here=[(i,h) for i,h in enumerate(case['hazards']) if (h['x'],h['y'])==(x,y)]
            live=any(i in row.get('active_hazards',[]) for i,_ in hazard_here)
            if live: fill='#f1aaa7'
            elif hazard_here: fill='#f0f3f5'
            else: fill='#f7f9fc'
            d.rectangle((X,Y,X+CELL_PX,Y+CELL_PX),fill=fill,outline='#cbd5e1',width=2)
            if live:
                d.text((X+28,Y+29),'!',fill='#981f19',font=font(24,True))
            if hazard_here and not live:
                d.text((X+30,Y+31),'·',fill='#7d8898',font=font(22))
    def gc(c):return GRID_X+(c[0]+.5)*CELL_PX,GRID_Y+(c[1]+.5)*CELL_PX
    p=[tuple(x) for x in plan['path']]
    for a,b in zip(p,p[1:]):
        d.line((*gc(a),*gc(b)),fill='#2581c4',width=7)
    sx,sy=gc(p[0]); gx,gy=gc(p[-1])
    d.ellipse((sx-18,sy-18,sx+18,sy+18),fill='#269e6c')
    d.text((sx-5,sy-11),'S',fill='white',font=font(15,True))
    d.ellipse((gx-18,gy-18,gx+18,gy+18),fill='#7e55c3')
    d.text((gx-7,gy-11),'G',fill='white',font=font(15,True))
    rx=GRID_X+CELL_PX/2+(row['x']/plan['cell_m'])*CELL_PX
    ry=GRID_Y+CELL_PX/2+(row['y']/plan['cell_m'])*CELL_PX
    yaw=row.get('yaw',0.0)
    # Draw a recognizable TOP-DOWN car symbol, oriented by MuJoCo yaw.
    # This is visual artwork, not a Yahboom mechanical or wheel-dynamics model.
    def car_pt(xx,yy):
        return (rx+xx*math.cos(yaw)-yy*math.sin(yaw),
                ry+xx*math.sin(yaw)+yy*math.cos(yaw))
    for xx in (-12,12):
        for yy in (-13,13):
            wheel=[car_pt(xx+dx,yy+dy) for dx,dy in
                   ((-5,-3),(5,-3),(5,3),(-5,3))]
            d.polygon(wheel,fill='#1d2534')
    chassis=[car_pt(xx,yy) for xx,yy in ((-19,-10),(19,-10),(19,10),(-19,10))]
    d.polygon(chassis,fill='#155a96')
    cabin=[car_pt(xx,yy) for xx,yy in ((-9,-7),(6,-7),(6,7),(-9,7))]
    d.polygon(cabin,fill='#8dd4f0')
    d.line([car_pt(13,-6),car_pt(13,6)],fill='#ffd052',width=4)
    d.text((54,513),'Red = active timed hazard     Gray = inactive     Blue = selected route',fill=SUB,font=font(13))
    # Side data panel
    X=526
    draw_round(d,(X,81,880,483),'#f5f8fc','#dce5ef',radius=12)
    y=101
    d.text((X+17,y),'CURRENT EXPERIMENT',fill=SUB,font=font(13,True)); y+=32
    d.text((X+17,y),str(case.get('name','scenario')).replace('_',' ').upper(),fill=INK,font=font(18,True)); y+=37
    d.text((X+17,y),f'Simulation time  {row["seconds"]:.2f} s',fill=INK,font=font(17)); y+=33
    d.text((X+17,y),f'Discrete tick     {row["tick"]:.2f}',fill=INK,font=font(17)); y+=33
    stat=row.get('status','WAIT')
    color='#0c774d' if stat=='GOAL_HOLD' else '#b37213' if stat=='WAIT' else '#155a96'
    d.text((X+17,y),f'Robot action    {stat}',fill=color,font=font(18,True)); y+=36
    d.text((X+17,y),f'Target waypoint  c{row.get("target_step",0)}',fill=INK,font=font(16)); y+=31
    d.text((X+17,y),f'Waypoints        {len(p)-1} moves',fill=INK,font=font(16)); y+=31
    d.text((X+17,y),'Waits  ' + ', '.join(map(str,plan['waits'])),fill=INK,font=font(16)); y+=31
    d.text((X+17,y),'RMC: '+proof_label,fill='#107b57' if proof_label.startswith('VERIFIED') else '#a14f16',font=font(13,True))
    banner=('2D RENDER FROM MUJOCO PHYSICS TRACE' if not preview
            else 'ANALYTICAL STORYBOARD ONLY - NOT MUJOCO OR RMC')
    d.text((44,553),banner,fill='#0a5979' if not preview else '#b35c17',font=font(12,True))
    if row.get('collision_flag'):
        draw_round(d,(522,492,880,534),'#fff0ee','#cf3d34',radius=7)
        d.text((540,502),'SIMULATION: POSSIBLE PHYSICAL COLLISION',fill='#aa2420',font=font(12,True))
    return im


def render(trace:list[dict],path,waits,case,proof_mode,out:Path,fps=8,preview=False):
    if not trace:
        raise ValueError('Cannot render empty trace')
    if fps<1 or fps>30:
        raise ValueError('fps out of range')
    out.mkdir(exist_ok=True,parents=True)
    plan={'path':path,'waits':waits,'cell_m':0.45}
    target_dt=1.0/fps
    samples=[]
    last=-1e30
    for row in trace:
        if row['seconds'] - last >=target_dt-1e-5:
            samples.append(row); last=row['seconds']
    if trace[-1] is not samples[-1]:
        samples.append(trace[-1])
    proof_label='VERIFIED MODEL' if proof_mode=='RMC' else 'ORACLE ONLY'
    frames=[frame(row,plan,case,proof_label,preview=preview) for row in samples]
    gif=out/('analytical_storyboard.gif' if preview else 'mujoco_motion.gif')
    frames[0].save(gif,save_all=True,append_images=frames[1:],duration=int(1000/fps),loop=0,optimize=True)
    png=out/('analytical_storyboard.png' if preview else 'mujoco_motion.png')
    frames[min(len(frames)//2,len(frames)-1)].save(png)
    video=None
    exe=shutil.which('ffmpeg')
    if exe and not preview:
        mp4=out/'mujoco_motion.mp4'
        cmd=[exe,'-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24',
           '-s',f'{W}x{H}','-r',str(fps),'-i','-','-an',
           '-vcodec','libx264','-preset','veryfast','-crf','24',
           '-pix_fmt','yuv420p',str(mp4)]
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            for f in frames:
                proc.stdin.write(f.tobytes())
            proc.stdin.close()
            err=proc.stderr.read().decode('utf-8',errors='replace')
            proc.stderr.close()
            proc.wait()
            if proc.returncode==0 and mp4.is_file(): video=str(mp4)
            else: (out/'video_warning.txt').write_text(err,encoding='utf-8')
        except BrokenPipeError:
            (out/'video_warning.txt').write_text('ffmpeg encoding failed; GIF is available\n')
            try:
                proc.stdin.close()
            except OSError:
                pass
            proc.stderr.close()
            proc.wait()
    return {'gif':str(gif),'png':str(png),'mp4':video,'frames':len(frames)}
