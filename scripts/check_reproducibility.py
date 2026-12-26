"""A minimal source/behavior checksum exercise; no RMC required."""
import hashlib
from rebeca_planner import Case, Candidate, Hazard, generate_model

def main():
    candidate=Candidate('straight',0,tuple((x,2) for x in range(5)))
    case=Case('check',5,(Hazard(2,2,2,4),))
    print('model_sha256:',hashlib.sha256(generate_model(candidate,case).encode()).hexdigest())
    print('Only generation tested; no RMC verdict was obtained.')

if __name__=='__main__':main()
