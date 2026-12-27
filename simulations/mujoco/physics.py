"""Lightweight holonomic planar proxy in the MuJoCo dynamics engine.

NOT a measured Yahboom dynamics model, not ROS, not a wheel-level digital twin.
The real MuJoCo engine integrates 3 actuated planar joints and tests contacts;
no kinematic teleportation is used for the vehicle. Hazards are scripted mocaps.
"""
from __future__ import annotations
from pathlib import Path
from typing import Callable
import csv
import math
import time
import xml.etree.ElementTree as ET

from timing import ExecutionSchedule, discrete_arrival_times, hazard_active

CELL=0.45                    # metres, for visuals/experiment; not Yahboom calibration
DT=0.01                      # physics integration step
BODY_HALF=(0.12,0.085)       # planar footprint approximation
OBSTACLE_HALF=0.13
MAX_V=0.90
MAX_W=3.0


def xml_model(hazards: list[dict], initial_cell=(0,2), cell_m=CELL)->str:
    """Assemble XML with XML-library to avoid code injection from scenario input."""
    root=ET.Element('mujoco',model='TimedRebecaPlanarProxy')
    ET.SubElement(root,'compiler',angle='radian')
    ET.SubElement(root,'option',timestep=str(DT),gravity='0 0 -9.81',integrator='Euler')
    default=ET.SubElement(root,'default')
    ET.SubElement(default,'joint',damping='0.8',armature='0.03')
    world=ET.SubElement(root,'worldbody')
    ET.SubElement(world,'geom',name='ground',type='plane',size='5 5 0.05',rgba='0.91 0.95 0.98 1',contype='0',conaffinity='0')
    ET.SubElement(world,'light',pos='0 0 6',dir='0 0 -1')
    # Top-down camera and ground markings are visual aids only.
    ET.SubElement(world,'camera',name='top_down',pos='0.9 0.9 4.5',euler='0 0 0')
    for i in range(5):
        for j in range(5):
            ET.SubElement(world,'geom',name=f'floor_tile_{i}_{j}',type='box',
                pos=f'{i*cell_m:.5f} {j*cell_m:.5f} -0.003',
                size=f'{cell_m*.49:.5f} {cell_m*.49:.5f} 0.002',
                rgba=('0.85 0.91 0.95 1' if (i+j)%2 else '0.91 0.95 0.98 1'),
                contype='0',conaffinity='0')
    # Start/goal are static visual markers; they are not obstacles or constraints.
    ET.SubElement(world,'geom',name='start_marker',type='cylinder',
        pos=f'{initial_cell[0]*cell_m:.5f} {initial_cell[1]*cell_m:.5f} 0.007',
        size='0.035 0.003',rgba='0.11 0.67 0.42 1',contype='0',conaffinity='0')
    car=ET.SubElement(world,'body',name='robot',pos='0 0 0.17')
    ET.SubElement(car,'joint',name='world_x',type='slide',axis='1 0 0')
    ET.SubElement(car,'joint',name='world_y',type='slide',axis='0 1 0')
    ET.SubElement(car,'joint',name='yaw',type='hinge',axis='0 0 1')
    ET.SubElement(car,'geom',name='robot_chassis',type='box',size='0.12 0.085 0.060',mass='1.5',rgba='0.08 0.44 0.75 1')
    ET.SubElement(car,'geom',name='robot_front',type='box',pos='0.085 0 0.063',size='0.035 0.06 0.015',rgba='0.96 0.67 0.13 1',contype='0',conaffinity='0',mass='0.01')
    # Four *decorative* wheels and cab: the underlying physics remains
    # the explicit 3-DOF holonomic planar proxy, NOT wheel dynamics.
    for sign_x in (-1, 1):
        for sign_y in (-1, 1):
            ET.SubElement(car,'geom',name=f'wheel_{sign_x}_{sign_y}',type='cylinder',
                pos=f'{sign_x*.079:.4f} {sign_y*.101:.4f} -0.031',
                size='0.033 0.022',euler='1.570796327 0 0',
                rgba='0.12 0.15 0.2 1',contype='0',conaffinity='0',mass='0')
    ET.SubElement(car,'geom',name='cab_window',type='box',pos='-0.017 0 0.064',
        size='0.051 0.061 0.006',rgba='0.52 0.80 0.96 1',
        contype='0',conaffinity='0',mass='0')
    for idx, h in enumerate(hazards):
        body=ET.SubElement(world,'body',name=f'hazard_{idx}',mocap='true',
            pos=f'{h["x"]*cell_m:.5f} {h["y"]*cell_m:.5f} -5')
        ET.SubElement(body,'geom',name=f'hazard_geom_{idx}',type='box',
            size=f'{OBSTACLE_HALF} {OBSTACLE_HALF} 0.13',rgba='0.83 0.19 0.17 0.88',
            contype='1',conaffinity='1')
    actuators=ET.SubElement(root,'actuator')
    for name in ('world_x','world_y'):
        ET.SubElement(actuators,'velocity',name='vel_'+name,joint=name,
          kv='55',ctrllimited='true',ctrlrange=f'-{MAX_V} {MAX_V}',
          forcelimited='true',forcerange='-40 40')
    ET.SubElement(actuators,'velocity',name='vel_yaw',joint='yaw',kv='25',
          ctrlrange=f'-{MAX_W} {MAX_W}',ctrllimited='true',
          forcerange='-12 12',forcelimited='true')
    return ET.tostring(root, encoding='unicode')


def angle_delta(target:float,current:float)->float:
    return (target-current+math.pi)%(2*math.pi)-math.pi


def controller(x:float,y:float,yaw:float,target:tuple[float,float],
               yaw_target:float)->tuple[float,float,float]:
    return (max(-MAX_V,min(MAX_V,4.0*(target[0]-x))),
            max(-MAX_V,min(MAX_V,4.0*(target[1]-y))),
            max(-MAX_W,min(MAX_W,6.0*angle_delta(yaw_target,yaw))))


def run_mujoco(path: tuple[tuple[int,int], ...], waits:tuple[int,...],
               scenario:dict, out:Path, ds:int=0, da:int=0,
               seconds_per_tick:float=1.0, record_hz:int=15,
               callback:Callable[[dict],None]|None=None, viewer:bool=False) ->dict:
    try:
        import mujoco
    except ImportError as exc:
        raise RuntimeError('MuJoCo not installed. Run: python -m pip install mujoco') from exc
    if len(waits)!=len(path)-2:
        raise ValueError('Path/wait-vector mismatch')
    hazards=scenario['hazards']
    arrivals=discrete_arrival_times(waits,ds,da)
    schedule=ExecutionSchedule(arrivals,seconds_per_tick,0.88*seconds_per_tick)
    out.mkdir(parents=True,exist_ok=True)
    mjcf=xml_model(hazards,path[0])
    (out/'planar_proxy.xml').write_text(mjcf+'\n',encoding='utf-8')
    model=mujoco.MjModel.from_xml_string(mjcf)
    data=mujoco.MjData(model)
    data.qpos[0] = path[0][0]*CELL
    data.qpos[1] = path[0][1]*CELL
    mujoco.mj_forward(model,data)
    # Use mocap ID, not body ID, to locate obstacle geometry.
    mids=[model.body(f'hazard_{i}').mocapid[0] for i in range(len(hazards))]
    # Make the vehicle's normal state fully subject to mj_step() dynamics.
    last_time=arrivals[-1]*seconds_per_tick + 1.2
    sample_every=max(1,int(round(1/(record_hz*model.opt.timestep))))
    max_steps=int(math.ceil(last_time/model.opt.timestep))
    trace=[]; hit_steps=[]
    frames_step=set()
    for k in range(max_steps+1):
        now=float(data.time)
        for mid,h in zip(mids,hazards):
            active=hazard_active(h['start'],h['end'],now,seconds_per_tick)
            data.mocap_pos[mid]=[h['x']*CELL,h['y']*CELL,0.13 if active else -5]
            data.mocap_quat[mid]=[1,0,0,0]
        target_ix=schedule.active_destination(now)
        target=path[target_ix]
        tx,ty=target[0]*CELL,target[1]*CELL
        x,y,yaw=map(float,data.qpos[:3])
        if target_ix>0:
            prev=path[target_ix-1]
            desired_yaw=math.atan2(target[1]-prev[1],target[0]-prev[0])
        else:
            desired_yaw=0.0
        vx,vy,wz=controller(x,y,yaw,(tx,ty),desired_yaw)
        data.ctrl[:]=[vx,vy,wz]
        # Conservative axis-aligned footprint threshold detects approximate overlap.
        collisions=[idx for idx,h in enumerate(hazards)
           if hazard_active(h['start'],h['end'],now,seconds_per_tick)
           and abs(x-h['x']*CELL)<=(BODY_HALF[0]+OBSTACLE_HALF)
           and abs(y-h['y']*CELL)<=(BODY_HALF[1]+OBSTACLE_HALF)]
        if collisions and (not hit_steps or hit_steps[-1]['hazards'] != collisions):
            hit_steps.append({'seconds':round(now,3),'hazards':collisions,'robot_x':round(x,3),'robot_y':round(y,3)})
        if k%sample_every==0 or k==max_steps:
            item={
              'seconds':round(now,3),'tick':round(now/seconds_per_tick,3),
              'x':round(x,5),'y':round(y,5),'yaw':round(yaw,5),
              'target_step':target_ix,'status':schedule.action(now),
              'target_x':target[0],'target_y':target[1],
              'active_hazards':[i for i,h in enumerate(hazards)
                if hazard_active(h['start'],h['end'],now,seconds_per_tick)],
              'collision_flag':bool(collisions),
            }
            trace.append(item)
            if callback:
                callback(item)
        if viewer and k==0:
            try:
                import mujoco.viewer
                vctx=mujoco.viewer.launch_passive(model,data)
            except Exception as exc:
                raise RuntimeError('Interactive MuJoCo viewer requires a working graphical display') from exc
        if viewer and k%10==0:
            vctx.sync()
        if viewer:
            time.sleep(DT)
        if k!=max_steps:
            mujoco.mj_step(model,data)
    if viewer:
        vctx.close()
    goal=(path[-1][0]*CELL,path[-1][1]*CELL)
    final_error=math.dist(tuple(map(float,data.qpos[:2])),goal)
    max_arrival_error=0.0
    arrivals_observed=[]
    for i, t in enumerate(arrivals):
        expected=t*seconds_per_tick
        nearest=min(trace,key=lambda r:abs(r['seconds']-expected))
        error=math.dist((nearest['x'],nearest['y']),
                        (path[i][0]*CELL,path[i][1]*CELL))
        max_arrival_error=max(max_arrival_error,error)
        arrivals_observed.append({'step':i,'planned_tick':t,'error_m':round(error,4)})
    with (out/'physics_trajectory.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f, fieldnames=[*trace[0].keys()], extrasaction='ignore')
        w.writeheader()
        for row in trace:
            row=dict(row)
            row['active_hazards']=','.join(map(str,row['active_hazards']))
            w.writerow(row)
    return {'engine':'mujoco','mujoco_version':getattr(mujoco,'__version__','unknown'),
       'replay_delays':{'ds':ds,'da':da},'simulated_duration_seconds':round(float(data.time),3),
       'seconds_per_discrete_tick':seconds_per_tick,
       'nominal_arrival_ticks':list(arrivals),
       'final_goal_error_m':round(final_error,4),
       'max_waypoint_error_at_nominal_ticks_m':round(max_arrival_error,4),
       'arrival_position_errors':arrivals_observed,
       'observed_collision_events':hit_steps,
       'any_approximate_footprint_overlap':bool(hit_steps),
       'trace_samples':len(trace),
       'physics_experiment_pass':not hit_steps and final_error<0.08 and max_arrival_error<0.10,
       'clearance_note':'Approximate axis-aligned footprint, not a formally verified continuous collision model',
       'proxy_note':'3 actuated planar joints; neither wheel-level Yahboom digital twin nor ROS controller'},trace
