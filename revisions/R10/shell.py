"""R10 swept upholstery. CAD and removable cover seam lines share the same vertices (mm)."""
import math
import json
from pathlib import Path
import numpy as np
from dataclasses import dataclass

START,END=845,2205
Z=125
MAT_END=710
@dataclass
class Piece:
    key:str
    axis:int
    start:float
    end:float
    outline:list
    group:str
    material:str='outer'
    service:bool=True

    def ring(self,q):
        a=np.array(self.outline,float)
        return np.insert(a,self.axis,q,axis=1)
    def panels(self):
        a,b=self.ring(self.start),self.ring(self.end)
        base=dict(parent=self.key,material=self.material,seam_allowance_mm=12,quantity=1)
        yield dict(base,id=self.key+'_M',grid_mm=np.stack([np.vstack([r,r[0]]) for r in [a,b]]).tolist(),
                   service_zip=self.service)
        for k,r in zip(('A','B'),(a,b)):
            yield dict(base,id=self.key+'_'+k,outline_mm=r[:,[j for j in range(3) if j!=self.axis]].tolist(),
                       xyz_border_mm=r.tolist(),service_zip=False)

def arc(y,z,h,w,lo=0,hi=180,n=16):
    return [(round(y+h*math.cos(t),6),round(z+w*math.sin(t),6)) for t in np.deg2rad(np.linspace(lo,hi,n+1))]
def rect(a,b,h,H):
    return [(a,h),(b,h),(b,H),(a,H)]
def bank(y):
    # Straight bottom and flat shoulders of the core, radius 83 on the crest.
    return [(y+66,125)]+arc(y+66,142,17,17,-90,0,4)[1:]+arc(y,262,83,83,0,180,20)+arc(y-66,142,17,17,180,270,4)
def plan():
    p=[]
    def add(*a):p.append(Piece(*a))
    add('F10_DECK',0,260,2280,[(-400,45),(400,45),(400,125),(298,125),(-298,125),(-400,125)],'base')
    for i,(a,b) in enumerate([(260,1110),(1210,1290),(1390,2280)]):
        add('F10_FOOT'+str(i),0,a,b,rect(-400,400,0,45),'sole','technical',False)
    add('E10_MAT',0,845,2205,rect(400,MAT_END,0,125),'mat')
    # The rear cushion and its narrower central return have a shared tangent.
    def back_z(x):return 230+(-121-math.cos(math.radians(35))*(x-1050))/math.sin(math.radians(35))
    nose=1050+(-121+105*math.sin(math.radians(35)))/math.cos(math.radians(35))
    back=[(260,125),(845,125),(845,back_z(845)),(590,back_z(590)),(540,755),(485,792),
          (400,813),(335,809),(290,790),(260,762)]
    add('B10_RAMP',1,-400,400,back,'back')
    add('B10_LUMBAR',1,-215,215,[(845,125),(nose,125),(845,back_z(845))],'back')
    for sy,side in [(-1,'L'),(1,'R')]:
        add('B10_'+side,0,START,END,bank(sy*298)+[(sy*298,125)],'roll_'+side)
    # Hood and rear cap are generated from one continuous outer rail.
    hood=[(438,125)]+arc(0,835,438,425,n=36)+[(-438,125)]
    add('H10_ARCH',0,260,835,hood+[(-400,125)]+arc(0,835,400,387,180,0,36)+[(400,125)],'hood')
    add('H10_REAR',0,220,260,hood,'hood')
    # A soft shoulder arch open around the head. Its sides attach at both crests.
    shoulder=[(298,345),(360,395),(395,540)]+arc(0,617,395,186,n=28)+[(-395,540),(-360,395),(-298,345),
              (-276,370),(-328,415),(-360,542)]+arc(0,617,360,153,180,0,28)+[(360,542),(328,415),(276,370)]
    add('S10_SHOULDER',0,845,1035,shoulder,'wrap')
    # Keyboard canopy has a left fabric return, unclips at right. No heater.
    add('K10_BROW',1,-268,268,[(1035,747),(1085,618),(1108,618),(1108,649),(1058,785),(1035,785)],'keyboard')
    # 2 mm bevel at lower free edge clears the opposite cheek throughout the swing.
    add('K10_BRIDGE',0,1108,1300,[(-268,618),(266,618),(268,649),(-268,649)],'flap','outer',False)
    for sign,side in [(1,'R'),(-1,'L')]:
        first,last=sorted((sign*268,sign*288))
        add('K10_'+side,1,first,last,[(1035,509),(1300,583),(1300,649),(1108,649),(1058,785),(1035,785)],'keyboard')
    # One 54 mm crown, rolling down onto the crests of both bolsters.
    quilt=[(298,345),(306,362),(295,386),(263,406),(208,417),(132,422),(0,424),(-132,422),(-208,417),
           (-263,406),(-295,386),(-306,362),(-298,345),(-263,351),(-208,361),(-132,368),(0,370),
           (132,368),(208,361),(263,351)]
    add('L10_QUILT',0,1035,END,quilt,'quilt')
    add('L10_TOE',0,END,2280,[(380,125),(380,272),(364,318),(306,362)]+quilt[2:12]+[(-364,318),(-380,272),(-380,125)],'toe')
    return p

def specs(routes):
    pieces=plan()
    panels=[d for p in pieces for d in p.panels()]
    joins=[]
    def joint(k,t,a,b,L,**extra):joins.append(dict(id=k,type=t,a=a,b=b,length_mm=L,**extra))
    def rail(k,i,start=0,end=1):return [k+'_M','rail'+str(i),start,end]
    for i,side,z in [(0,'R','Z01'),(12,'L','Z06')]:
        joint(z,'zipper',rail('L10_QUILT',i),rail('B10_'+side,15,190/1360,1),1170)
        j=0 if side=='R' else 34
        joint('S_'+side,'release',rail('S10_SHOULDER',j),rail('B10_'+side,15,0,190/1360),190,width_mm=28)
    for k,t in [('Z05a',0),('Z05b',1)]:
        # Contact flaps on the underside of the right roll, reachable via a flat pull.
        u,v=(0,105/1360) if not t else (1-105/1360,1)
        joint(k,'release',rail('B10_R',31,u,v),rail('F10_DECK',3,(585+1360*u)/2020,(585+1360*v)/2020),105,
              width_mm=40,pull_mm=1470 if t else 485,pull_sleeve_mm=1160 if t else 180,
              pull_ref=rail('B10_R',5,0.14,0.993) if t else rail('B10_R',5,0,180/1360))

    joint('Z02','zipper',['H10_ARCH_M','start',0,hoodfraction(pieces)],['H10_REAR_B','perimeter',0,rearfraction(pieces)],hoodlength(pieces))
    joint("B_L_FIX","release",rail("B10_L",31),rail("F10_DECK",4,585/2020,1945/2020),1360)
    for side,ab in [('R','B'),('L','A')]:
        joint("K_"+side,"hinge" if side=='L' else "release",rail('K10_BRIDGE',2 if side=='R' else 3,1,0),
              ["K10_"+side+"_"+('A' if side=='R' else 'B'),'edge2'],192,width_mm=24)
        joint("BROW_"+side,"sew",["K10_BROW_"+ab,'edge3'],
              ["K10_"+side+"_"+('A' if side=='R' else 'B'),'edge3'],math.hypot(50,136))
        y=288 if side=='R' else -288
        joint('K_S_'+side,'release',['S10_SHOULDER_B','line',[y,735],[y,715]],
              ['K10_'+side+'_'+ab,'edge5',50/276,70/276],20,width_mm=18)
        joint('H_B_'+side,'release',['H10_ARCH_M','rail'+str(77 if side=='R' else 39),20/575,535/575],
              ['B10_RAMP_'+ab,'edge0',20/585,535/585],515,width_mm=24)
    joint('BACK_CENTER','release',rail('B10_RAMP',1,185/800,615/800),rail('B10_LUMBAR',0),430)
    for i,(a,b) in enumerate([(260,1110),(1210,1290),(1390,2280)]):
        for side,j,k in [('R',1,2),('L',0,3)]:
            joint('F_'+str(i)+side,'sew',rail('F10_DECK',j,(a-260)/2020,(b-260)/2020),
                  rail('F10_FOOT'+str(i),k),b-a)
    joint('MAT_R','release',rail('F10_DECK',2,585/2020,1945/2020),rail('E10_MAT',3),1360)
    joint('BACK_BASE','release',['F10_DECK_M','start',980/1760,1580/1760],rail('B10_RAMP',0,700/800,100/800),600)
    joint('TOE_BASE','release',['F10_DECK_M','end',900/1760,1660/1760],['L10_TOE_B','edge16',1,0],760)
    def interval(name,a,b):
        d=lengths(pieces,name)
        return [float(sum(d[:i])/sum(d)) for i in [a,b]]
    joint('TOE','release',['L10_QUILT_M','end',*interval('L10_QUILT',3,9)],
          ['L10_TOE_A','perimeter',*interval('L10_TOE',5,11)],float(lengths(pieces,'L10_QUILT')[3:9].sum()))
    return dict(panels=panels,joins=joins,routes=routes)
def lengths(pieces,name):
    v=next(p for p in pieces if p.key==name).ring(0)
    return np.linalg.norm(np.diff(np.vstack([v,v[0]]),axis=0),axis=1)
def hoodlength(p):return float(lengths(p,'H10_REAR')[:-1].sum())
def hoodfraction(p):return hoodlength(p)/float(lengths(p,'H10_ARCH').sum())
def rearfraction(p):return hoodlength(p)/float(lengths(p,'H10_REAR').sum())
if __name__=='__main__':
    import sys
    Path(sys.argv[1]).write_text(json.dumps(specs([]),indent=2))
