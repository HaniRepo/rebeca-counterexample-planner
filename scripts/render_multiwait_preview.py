#!/usr/bin/env python3
"""Optional Pillow-based GitHub GIF preview for the multi-wait strict-gain case.

This visual is generated directly from the discrete timing equations. It does
NOT run the Rebeca model checker; RMC evidence is a separate command.
"""
from pathlib import Path
import sys

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as exc:
    raise SystemExit('Optional preview generator requires Pillow: pip install pillow') from exc

from rebeca_planner import multiwait as mw

ROOT=Path(__file__).resolve().parents[1]
PATH=tuple((x,2) for x in range(5))
CASE=mw.Case('multiwait_strict_gain',5,(mw.Hazard(1,2,5,6),mw.Hazard(3,2,4,6)))
SCALAR=mw.MultiWaitCandidate('direct',(0,0,0),PATH)
MULTI=mw.MultiWaitCandidate('direct',(0,4,0),PATH)
DS,DA=0,1                  # Illustrative feasible delay realization
WIDTH,HEIGHT=940,446
START_X=(50,492)
START_Y=80
CELL=74


def font(size,bold=False):
    p='/usr/share/fonts/truetype/dejavu/DejaVuSans' + ('-Bold' if bold else '') + '.ttf'
    try:
        return ImageFont.truetype(p,size)
    except OSError:
        return ImageFont.load_default()


def state_at(plan,tick):
    step=0
    for k in range(1,len(plan.path)):
        if mw.time_at_step(plan,k,DS,DA)<=tick:
            step=k
    return step,plan.path[step]


def frame(tick):
    im=Image.new('RGB',(WIDTH,HEIGHT),'#f8fafc')
    dr=ImageDraw.Draw(im)
    dr.text((36,14),'Timed Rebeca: single wait vs. waypoint-dependent waits',font=font(19,True),fill='#0f172a')
    dr.text((36,42),f'tick={tick}  |  ds={DS}, da={DA}  |  red = occupied timed hazard',font=font(14),fill='#64748b')
    for i,plan in enumerate((SCALAR,MULTI)):
        left=START_X[i]
        label='BEFORE · w=(0,0,0)' if i==0 else 'AFTER · w=(0,4,0)'
        dr.text((left,69),label,font=font(16,True),fill=('#dc2626' if i==0 else '#047857'))
        top=104
        for y in range(5):
            for x in range(5):
                active=any(h.x==x and h.y==y and h.start<=tick<=h.end for h in CASE.hazards)
                color='#fca5a5' if active else '#ffffff'
                dr.rectangle((left+x*CELL,top+y*CELL,left+(x+1)*CELL,top+(y+1)*CELL),fill=color,outline='#cbd5e1',width=2)
        yy=top+2.5*CELL
        dr.line((left+.5*CELL,yy,left+4.5*CELL,yy),fill='#93c5fd',width=8)
        step,(px,py)=state_at(plan,tick)
        collision=any((px,py)==(h.x,h.y) and h.start<=tick<=h.end for h in CASE.hazards)
        # Left-hand run is deliberately stopped at its first collision.
        if i==0 and tick>=4:
            step,px,py=3,3,2
            collision=True
        cx=left+(px+.5)*CELL;cy=top+(py+.5)*CELL
        dr.ellipse((cx-22,cy-22,cx+22,cy+22),fill='#dc2626' if collision else '#0369a1')
        dr.text((cx-5,cy-10),'R',font=font(16,True),fill='white')
        if i==0 and tick>=4:
            status='COLLISION at tick 4'
            fg='#dc2626'
        elif i==1 and tick in range(3,8):
            status='WAITING at c2; w3=4'
            fg='#0f766e'
        elif i==1 and tick>=8:
            status='SAFE: c3 reached after hazard clears'
            fg='#047857'
        else:
            status=f'Waypoint c{step}; next arrival: '+ (str(mw.time_at_step(plan,step+1,DS,DA)) if step<4 else 'goal')
            fg='#334155'
        dr.text((left,HEIGHT-29),status,font=font(13,True),fill=fg)
    return im


def main():
    dest=ROOT/'docs/assets/multiwait_demo.gif'
    dest.parent.mkdir(parents=True,exist_ok=True)
    frames=[frame(t) for t in range(0,12)]
    # Hold the last frame for the final verdict.
    frames[0].save(dest,save_all=True,append_images=frames[1:],duration=[650]*11+[1600],loop=0,optimize=True)
    frames[6].save(dest.with_suffix('.png'))
    print(dest)


if __name__=='__main__':
    main()
