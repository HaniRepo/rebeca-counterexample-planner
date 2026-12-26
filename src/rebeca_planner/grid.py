"""Bounded grid route enumeration; current first move is fixed (0,2)->(1,2)."""
from __future__ import annotations
import heapq
from .model import Candidate

class PathSearchError(RuntimeError):
    pass

def k_shortest_prefix_paths(n:int,k:int,max_suffix_steps:int|None=None) -> list[tuple[tuple[int,int],...]]:
    """A*-ordered enumeration of K LOOP-FREE grid paths from current waypoint to goal.

    Search begins at (1,2), while the already executed prefix ((0,2),(1,2))
    is retained for compatibility with the Day 10 model's global time origin.
    It does not use or assume knowledge of any hidden obstacles.
    """
    if n<5 or n>10: raise ValueError('Grid size must be 5..10')
    if not 1<=k<=30: raise ValueError('k must be 1..30')
    source=(1,2); goal=(n-1,2); prefix=((0,2),source)
    max_suffix_steps=max_suffix_steps or (n+6)
    if max_suffix_steps<n-2: raise ValueError('Search depth too small to reach goal')
    h=lambda point:abs(point[0]-goal[0])+abs(point[1]-goal[1])
    heap=[(h(source),0,(source,))]
    answers=[]; expansions=0
    while heap and len(answers)<k:
        f,g,suffix=heapq.heappop(heap)
        expansions+=1
        if expansions>150_000:
            raise PathSearchError('Bounded path enumerator exceeded expansion limit')
        pos=suffix[-1]
        if pos==goal:
            full=prefix+suffix[1:]
            if len(set(full))!=len(full):raise AssertionError('Repeated route cell')
            answers.append(full)
            continue
        if g>=max_suffix_steps:continue
        x,y=pos
        # Fixed, deterministic neighbor ordering, but sorted by A* priority.
        for nxt in ((x+1,y),(x,y-1),(x,y+1),(x-1,y)):
            nx,ny=nxt
            if not (0<=nx<n and 0<=ny<n):continue
            if nxt in prefix or nxt in suffix:continue
            new=suffix+(nxt,)
            ng=g+1
            if ng+h(nxt)>max_suffix_steps:continue
            heapq.heappush(heap,(ng+h(nxt),ng,new))
    if not answers:raise PathSearchError('No geometric candidate paths were generated')
    if answers[0]!=tuple((x,2) for x in range(n)):
        raise PathSearchError('Expected initial shortest path to be the straight route')
    return answers


def make_candidates(n:int,k_paths:int,max_wait:int):
    paths=k_shortest_prefix_paths(n,k_paths)
    candidates=[]
    for idx,path in enumerate(paths):
        name='direct' if idx==0 else f'auto_{idx:02d}'
        for w in range(max_wait+1):
            candidates.append(Candidate(name,w,path))
    route_index={'direct':0,**{f'auto_{idx:02d}':idx for idx in range(1,len(paths))}}
    candidates.sort(key=lambda c:(c.worst_case_goal_tick,route_index[c.route],c.wait))
    return paths,candidates
