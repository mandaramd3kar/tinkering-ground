"""Somewhere Beyond the Sun — procedural film renderer."""
import math, random, sys, subprocess, time
from math import sin, cos, pi, tau
import numpy as np
import moderngl as gl
from PIL import Image, ImageFont, ImageDraw

ctx = gl.create_standalone_context()
W,H = 1280,720
fps = 24
target = ctx.simple_framebuffer((W,H),components=4,samples=4)
out = ctx.simple_framebuffer((W,H),components=4)
V = np.array
def unit(p): return p/np.linalg.norm(p)
def rgb(c): return V(bytes_to_list(c))/255 if isinstance(c,str) else V(c)
def bytes_to_list(c): return list(bytes.fromhex(c))
def smooth(x):
    x = min(1,max(0,x))
    return x*x*(3-2*x)

class Model:
    def __init__(self): self.parts=[]
    def tris(self,pts,color):
        p=np.asarray(pts).reshape(-1,3,3)
        n=np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0])
        n/=np.maximum(1e-8,np.linalg.norm(n,axis=1)[:,None])
        self.parts.append(np.concatenate([p,np.broadcast_to(n[:,None],p.shape),np.broadcast_to(rgb(color),p.shape)],2))
    def skin(self,rings,c):
        a=np.asarray(rings)
        b=np.roll(a,1,axis=1)
        self.tris(np.stack([a[:-1],b[:-1],a[1:],a[1:],b[:-1],b[1:]],2),c)
    def lathe(self,p,rings,c,n=12):
        t=np.arange(n)*tau/n
        self.skin([np.stack([r*np.cos(t),np.full(n,y),r*np.sin(t)],1)+p for y,r in rings],c)
    def ball(self,p,s,c,n=9):
        t=np.arange(n)*tau/n
        self.skin([np.stack([np.cos(t)*cos(a),np.full(n,sin(a)),np.sin(t)*cos(a)],1)*s+p for a in np.linspace(-pi/2,pi/2,n//2+2)],c)
    def rod(self,a,b,r,c,n=6):
        d=unit(np.subtract(b,a))
        u=unit(np.cross(d,[0,1,0] if abs(d[1])<.95 else [1,0,0]))
        t=np.arange(n)[:,None]*tau/n
        v=r*(u*np.cos(t)+np.cross(d,u)*np.sin(t))
        self.skin([a+v,b+v],c)
    def ring(self,p,r,w,c,n=96):
        t=np.arange(n)[:,None]*tau/n
        radial=np.hstack([np.cos(t),np.sin(t),t*0])
        self.skin([p+radial*(r+w*cos(a))+V([0,0,w*sin(a)]) for a in np.linspace(0,tau,8)],c)
    def bake(self):
        data=np.concatenate(self.parts).astype('f')
        self.buf=ctx.buffer(data)
        self.va=ctx.vertex_array(mesh,[(self.buf,'3f 3f 3f','pos','normal','color')])
        self.parts.clear()
        return self
    def draw(self,p=(0,0,0),yaw=0,roll=0,scale=1):
        mesh['offset'].value=tuple(p)
        mesh['angles'].value=(yaw,roll,scale)
        self.va.render()
    def release(self):
        self.va.release()
        self.buf.release()

common="""#version 330
uniform vec3 eye,front,right,up,sun;
uniform float tm,warm,lens;
vec3 haze(vec3 d){
    return mix(vec3(1.,.89,.70),vec3(1.,.69,.48),warm)+vec3(.35,.24,.13)*pow(max(0.,dot(d,sun)),8.);
}
"""
mesh=ctx.program(vertex_shader=common+"""
in vec3 pos,normal,color;
uniform vec3 offset,angles;
out vec3 col;
mat2 rot(float a){return mat2(cos(a),sin(a),-sin(a),cos(a));}
vec3 spin(vec3 p){p.xy=rot(angles.y)*p.xy;p.xz=rot(angles.x)*p.xz;return p;}
void main(){
    vec3 p=spin(pos)*angles.z+offset-eye;
    vec3 n=spin(normal);
    if(dot(n,p)>0.) n=-n;
    float z=dot(front,p);
    gl_Position=vec4(dot(p,right)*lens*.5625,dot(p,up)*lens,z*1.0002-.12,z);
    float light=max(0.,dot(n,sun));
    col=color*(vec3(.54,.58,.68)+.13*n.y+vec3(.59,.47,.28)*light);
    col+=vec3(.24,.14,.06)*pow(1.-abs(dot(normalize(p),n)),4.);
    if(color.r>1.)col=color;
    col=mix(col,haze(normalize(p)),1.-exp(-.0055*max(z-8.,0.)));
}""",fragment_shader="""#version 330
in vec3 col;out vec4 frag;
void main(){frag=vec4(col,1.);}
""")
quad="""#version 330
out vec2 uv;
void main(){uv=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(uv*2.-1.,0.,1.);}
"""
def screen(src):
    prog=ctx.program(vertex_shader=quad,fragment_shader=common+"in vec2 uv;out vec4 frag;\n"+src)
    return prog,ctx.vertex_array(prog,[])

sky,skyva=screen("""
uniform sampler2D noiseTex;
float noise(vec2 p){return texture(noiseTex,p/256.).r;}
float clouds(vec2 p){
    return noise(p)*.55+noise(p*2.1)*.25+noise(p*4.3)*.13+noise(p*9.)*.07;
}
void main(){
    vec2 q=uv*2.-1.;
    vec3 d=normalize(front*lens+right*q.x*1.77778+up*q.y);
    float h=abs(d.y);
    vec3 c=mix(haze(d),mix(vec3(.12,.62,.92),vec3(.35,.36,.72),warm),1.-exp(-h*4.));
    float a=length(d-sun);
    c+=vec3(1.,.74,.38)*(.19/(.16+5.*a)+.6*exp(-10.*a));
    c=mix(c,vec3(1.,1.,.91),1.-smoothstep(.055,.058,a));
    if(d.y>0.01){
        vec2 p=(eye.xz+d.xz*(95.-eye.y)/h)*.019+vec2(tm*.026,0.);
        float f=clouds(p);
        c=mix(c,mix(vec3(.99,.80,.74),vec3(1.,1.,.96),smoothstep(.48,.77,f)),smoothstep(.49,.74,f)*smoothstep(.015,.15,h));
    }else if(d.y<0.){
        vec2 p=eye.xz+d.xz*eye.y/h;
        vec2 w=p*vec2(.43,2.);
        float f=noise(w+vec2(0.,tm*.8))*.65+noise(w*2.-tm*.64)*.35;
        float k=abs(d.x-sun.x+.18*(f-.5));
        vec3 sea=mix(vec3(.025,.42,.57),vec3(.23,.89,.81),f);
        sea+=vec3(.9,.75,.48)*smoothstep(.68,.84,f)*.6;
        sea=mix(sea,c,.18+.8*exp(-h*6.));
        sea+=vec3(1.,.77,.45)*exp(-k*12.)*(.25+smoothstep(.46,.66,f)*1.5);
        c=mix(haze(d),sea,smoothstep(.0,.065,h));
    }
    frag=vec4(c,1.);
}""")
noise=ctx.texture((256,256),1,np.random.default_rng(77).integers(0,256,(256,256),dtype='u1').tobytes())
noise.build_mipmaps()
post,postva=screen("""
uniform sampler2D scene,caption;
uniform float opacity,fade;
void main(){
    vec3 c=texture(scene,uv).rgb;
    vec3 glow=vec3(0.);
    for(int i=0;i<12;i++){
        float a=float(i)*2.4;
        vec3 v=textureLod(scene,uv+vec2(.5625*cos(a),sin(a))*(.005+.003*float(i)),3.).rgb;
        glow+=max(vec3(0.),v-.76);
    }
    c+=glow*.055;
    c=(c-.5)*1.08+.49;
    c*=1.-.24*dot(uv-.5,uv-.5);
    vec4 text=texture(caption,vec2(uv.x,1.-uv.y));
    c=mix(c,text.rgb,opacity*text.a);
    frag=vec4(mix(vec3(1.,.94,.81),c,fade),1.);
}""")
tex=ctx.texture((W,H),4)
tex.repeat_x=tex.repeat_y=False
resolved=ctx.framebuffer([tex])
post['caption']=1
gold='ffc35d'
lit=(1.6,1.15,.62)
cream='fff3cf'
def island(m,p,r,theme):
    x,y,z=p
    n=16
    t=np.arange(n)*tau/n
    f=np.array([random.uniform(.85,1.1) for _ in t])
    def layer(h,w):
        return np.stack([np.cos(t)*w*f,np.full(n,h),np.sin(t)*w*f],1)*r+p
    for i,(a,b,c) in enumerate([((-1.65,.03),(-.68,.67),'535071'),((-.68,.67),(-.21,.94),'987688'),((-.21,.94),(-.06,1),'d29b78'),((-.06,1),(0,.99),'98ba54'),((0,.99),(.04,.0),'abda62')]):
        m.skin([layer(*a),layer(*b)],c)
    for j in range(7):
        a=random.random()*tau
        d=random.uniform(.14,.78)*r
        X,Z=x+d*cos(a),z+d*sin(a)
        if r>20 and abs(X)<9:continue
        s=r*random.uniform(.12,.34)
        m.lathe((X,y,Z),[(0,.09*s),(s,.045*s)],'71424a',6)
        color=random.choice([['ef7594','ffb99f','ffcc67'],['33a884','5ac385','e9cc4e'],['fc8c61','ffbb48','de5e62']][theme])
        for k in range(3):
            m.ball((X+s*.32*cos(k*2),y+s*(1.5-.23*k),Z+s*.32*sin(k*2)),s*V([.58,.59,.55]),color,7)
    for j in range(20):
        a=random.random()*tau
        m.ball((x+.81*r*cos(a),y+.04*r,z+.81*r*sin(a)),.035*r,random.choice([cream,gold,'ff5476']),4)

def tower(m,p,s):
    def section(profile,c):
        m.lathe(p,[(s*y,s*r) for y,r in profile],c,16)
    section([(0,.26),(.08,.22),(.88,.18),(.95,.23),(1,.21)],cream)
    section([(1,.24),(1.04,.24),(1.04,.19)],gold)
    section([(1.04,.22),(1.19,.13),(1.52,0)],'25939d')
    section([(1.45,.024),(1.66,.008)],gold)
    m.ball(V(p)+[0,1.57*s,0],.045*s,lit)
    for a in np.arange(10)*tau/10:
        m.ball(V(p)+V([.19*sin(a),.74,.19*cos(a)])*s,V([.031,.10,.031])*s,'364168',6)
    m.tris([V(p)+s*V(u) for u in [(0,1.65,0),(.29,1.59,0),(0,1.53,0)]],'e84e55')

def path(t):
    u=max(0,t-150)
    z=-5*t+u*u/12
    t-=9*smooth((t-161)/19)
    return V([3*sin(t*.125), 3+7*smooth(t/18)+2*sin(.22*t)-5*smooth((t-82)/14)+6*smooth((t-111)/12)-2*smooth((t-150)/20), z])
def balloon(m,p,s,c):
    for j in range(12):
        a=j*tau/12
        m.ball(p+s*V([.49*cos(a),0,.49*sin(a)]),s*V([.49,1.16,.49]),c if j%2 else cream,10)
        if j%3==0:m.rod(p+s*V([.42*cos(a),-.82,.42*sin(a)]),p+s*V([.16*cos(a),-1.62,.16*sin(a)]),.017*s,gold)
    m.lathe(p,[(-1.94*s,.19*s),(-1.57*s,.26*s),(-1.54*s,.27*s)],'9c522e')
def guitar(m,p,s,c):
    def dot(x,y,z,w,h,d,col):m.ball(p+s*V([x,y,z]),s*V([w,h,d]),col,16)
    dot(0,0,0,.72,.72,.21,c)
    dot(0,.79,0,.56,.55,.19,c)
    dot(0,.49,.18,.26,.26,.04,'422139')
    m.rod(p+[0,s,0],p+[0,3.35*s,0],.118*s,'66312a',8)
    dot(0,3.48,0,.19,.39,.1,gold)
    for j in range(6):
        x=(j-2.5)*.031*s
        m.rod(p+[x,-s*.19,s*.23],p+[x,s*3.6,s*.14],.007*s,lit,4)
        dot(.2*(-1)**j,3.28+j*.075,0,.087,.044,.04,cream)
    for j in range(12):m.rod(p+[-.12*s,(1.21+j*.16)*s,.12*s],p+[.12*s,(1.21+j*.16)*s,.12*s],.012*s,gold)

def world(k):
    random.seed(132+k)
    m=Model()
    for j in range(10):
        z=-150*k-j*15
        for sign in [-1,1]:
            r=random.uniform(4,11)
            x=sign*(r+random.uniform(6,18))
            y=random.uniform(1,10)
            if k==3: y=random.uniform(5,12)
            if k==5 and j>=5: x*=2.1
            if k==2: x*=1.85
            if k==4: x*=1.8
            island(m,V([x,y,z]),r,[0,0,1,1,2,0][k])
            if k!=2 and j%3==0:tower(m,V([x,y,z]),r*1.4)
            if k!=3 and j%4==1:balloon(m,V([x*1.3,y+random.uniform(10,21),z]),random.uniform(2,4),random.choice(['f05445','26bfc8','fc9b43']))
            if k==3:
                m.lathe((x,0,z),[(-1,r*1.2),(y*.7,r*.94),(y,r*.8)],'45797d',10)
            for q in range(2):
                X=sign*random.uniform(55,100)
                m.lathe((X,0,z),[(-1,32),(random.uniform(16,48),.2)],'5683a2',7)
    rainbow=['ff5064','ff9446','ffe25d','67eb89','40d9ff','918aff','f38ed8']
    if k==2:
        for j in range(8):
            p=path(63+j*3.55)
            for i,c in enumerate(rainbow):
                r=7+i*.36
                if j==0:
                    pts=[p+r*V([sin(a),cos(a),0]) for a in (0,tau/3,2*tau/3,0)]
                    for a,b in zip(pts,pts[1:]):m.rod(a,b,.135,c)
                else:m.ring(p,r,.195,c)
            m.ring(p,6.53,.065,lit)
    if k==3:
        for j in range(6):
            p=path(93+j*4)
            for sign in (-1,1):
                tower(m,V([sign*10,0,p[2]]),9)
            m.rod(V([-10,11,p[2]]),V([10,11,p[2]]),.082,lit)
            for q in range(1,6):
                m.rod(V([-10,11,p[2]-q*.45]),V([10,11,p[2]-q*.45]),.025,gold)
    if k==4:
        # A succession of outdoor concert platforms flanks the flight.
        for j in range(3):
            for side in (-1,1):
                p=V([side*12,6,-628-j*42])
                m.lathe(p,[(-4,0),(-1,6),(0,7),(0,0)],'9e503a',32)
                m.lathe(p,[(-.46,7.02),(-.21,7.02)],lit,32)
                for r in [5.5,5.9,6.35]:m.ring(p+[0,4,-2],r,.095,lit)
                for a in range(24):
                    m.ball(p+[5.5*cos(a*tau/24),4+5.5*sin(a*tau/24),-2],.17,lit)
                guitar(m,p+[0,1.9,0],2.55,'ea8537' if side==1 else 'df473e')
                for x in [-3.55,3.55]:
                    for y in [1.15,3.28]:
                        m.ball(p+[x,y,0],[1.15,1.15,.55],'342343')
                        m.ball(p+[x,y,.46],[.81,.81,.22],'93604d')
                        m.ball(p+[x,y,.64],[.39,.39,.13],'332539')
    if k==5:
        p=V([0,4,-846])
        island(m,p,24,0)
        for x,z,s in [(-13,0,14),(13,0,14),(-8,-5,21),(8,-5,21),(0,-9,28),(-6,8,11),(6,8,11)]:
            tower(m,p+[x,0,z],s)
        m.lathe(p,[(0,11),(8,11),(8.4,11.5),(8.6,0)],cream,32)
        for i in range(26):
            a=tau*i/26
            m.lathe(p+[10.6*sin(a),8,10.6*cos(a)],[(0,.78),(1.9,.78)],gold,6)
        for r in [4.2,4.55,4.83]:m.ring(p+[0,3.5,11.4],r,.15,gold)
        m.ball(p+[0,3.4,11.25],[4.1,4.1,.38],lit,36)
        for j in range(9):
            m.lathe(p+[0,0,12+j],[(0,4.5),(.28+(9-j)*.22,4.5),(.28+(9-j)*.22,0)],cream,16)
    return m.bake()

def guide():
    m=Model()
    bronze='df8537'
    blue='145877'
    m.ball((0,0,0),(.44,.67,.29),blue)
    m.ball((0,.77,0),(.32,.38,.34),bronze)
    m.ball((0,.86,.25),(.29,.15,.15),'194065')
    m.ball((0,1.24,0),(.08,.32,.22),'00ccbc')
    m.ring((0,.79,-.38),.55,.035,lit)
    for s in [-1,1]:
        m.ball((s*.44,.28,0),(.24,.24,.28),bronze)
        m.rod((s*.43,.3,0),(s*.79,-.42,.28),.13,blue)
        m.ball((s*.78,-.36,.28),(.16,.29,.19),bronze)
        m.rod((s*.17,-.34,0),(s*.24,-1.23,.32),.16,blue)
        m.ball((s*.25,-1.23,.35),(.19,.36,.18),bronze)
    wing=Model()
    for i in range(10):
        a=.56-i*.15
        end=V([.34+(3.1-.13*i)*cos(a),.26+(3.1-.13*i)*sin(a),0])
        q=V([.28,.16,0])
        mid=(end+q)*.5
        wing.tris([q,mid+[0,.31,0],end,q,end,mid-[0,.26,0]],gold if i%2 else bronze)
        wing.rod(q,end,.028,lit)
    return m.bake(),wing.bake()
guardian,wing=guide()
lights=[]
for c in ['ff4585','ffad22','21dafa']:
    m=Model()
    m.ball((0,0,0),.27,c,14)
    m.ring((0,0,0),.39,.023,lit,32)
    m.ball((0,0,.24),.105,lit)
    lights.append(m.bake())
dust=Model()
random.seed(34)
for j in range(750):
    x=random.uniform(-14,14)
    y=random.uniform(-9,11)
    z=random.uniform(-60,0)
    r=random.uniform(.015,.078)
    dust.tris([(x-r,y,z),(x,y+r*1.8,z),(x+r,y,z),(x-r,y,z),(x,y-r*1.8,z),(x+r,y,z)],random.choice([lit,lit,'ff99a1',cream]))
dust.bake()
titles=[
(3,13,'Somewhere Beyond the Sun','',True),
(31,38,'Smita','',False),(39,46,'Kush','',False),(47,54,'Neil','',False),
(60,69,'Pink Floyd','One ray of light. A sky full of colour.',False),
(90,99,'Dire Straits','I still know the way by heart.',False),
(120,132,'The Eagles','For a little while, we could fly.',False),
(168,179,'Home is wherever we find each other.','Smita    ·    Kush    ·    Neil',False)]
captions=[]
for start,end,title,sub,large in titles:
    im=Image.new('RGBA',(W,H))
    draw=ImageDraw.Draw(im)
    y=145 if large else 582
    for txt,size,Y,font in [(title,76 if large else 50,y,'pala'),(sub,27,y+54,'georgiai')]:
        f=ImageFont.truetype('C:/Windows/Fonts/'+font+'.ttf',size)
        draw.text((W/2,Y+2),txt,font=f,anchor='mm',fill='#452940',stroke_width=3,stroke_fill='#452940')
        draw.text((W/2,Y),txt,font=f,anchor='mm',fill='#fff7de',stroke_width=1,stroke_fill='#593347')
    captions.append((start,end,ctx.texture((W,H),4,im.tobytes())))
worlds={}
def frame(t):
    k=min(5,int(t/30))
    for j in list(worlds):
        if j<k-1 or j>k+2:worlds.pop(j).release()
    for j in range(max(0,k-1),min(6,k+3)):
        if j not in worlds:worlds[j]=world(j)
    eye=path(t)
    front=unit(V([.09*cos(.125*t),.062*cos(.22*t)+.04,-1]))
    if t>150:front=unit(front*(1-smooth((t-150)/22))+unit(V([0,9,-835])-eye)*smooth((t-150)/22))
    right=unit(np.cross(front,[0,1,.045*sin(.23*t)]))
    up=np.cross(right,front)
    warm=.76-.71*smooth(t/24)+.68*smooth((t-100)/58)
    sun=unit(V([.33*cos(t*.037),.13+.19*sin(t*pi/180),-1]))
    for shader in [sky,mesh]:
        for name,val in dict(eye=tuple(eye),front=tuple(front),up=tuple(up),right=tuple(right),sun=tuple(sun),tm=t,warm=warm,lens=1.66).items():
            if name in shader:shader[name]=val
    target.use()
    target.clear()
    ctx.disable(gl.DEPTH_TEST)
    noise.use()
    skyva.render(vertices=3)
    ctx.enable(gl.DEPTH_TEST)
    for m in worlds.values():m.draw()
    for j in [0,1]:
        dust.draw((sin(t*.4),8+sin(t*.55),60*math.ceil(eye[2]/60)-60*j))
    if 130<t<153:
        p=eye+[3*sin(t*.68),1+sin(t),-9-25*(1-smooth((t-130)/6))-60*smooth((t-146)/7)]
        a=.31*sin(t*1.15)
        size=smooth((t-130)/2)*smooth((153-t)/3)
        guardian.draw(p,0,a,size)
        for s in [0,pi]:wing.draw(p,s,(-a if s else a)+.21*sin(t*3),size)
    for j,m in enumerate(lights):
        begin=31+8*j if t<110 else 149+j*1.3
        if t<begin or 69<t<149:continue
        a=t*.94+j*tau/3
        p=eye+[2.4*sin(a*.66+j)+(-1)**j*10*(1-smooth((t-begin)/3)),.6+1.1*cos(a),-6-.86*sin(a)-35*smooth((t-56)/13)*(t<100)]
        f=smooth((t-161)/15)
        p=p*(1-f)+V([(j-1)*1.4,8,-833])*f
        for l in range(8):m.draw(p+[.16*l*cos(a),.1*l*sin(a),.25*l],t,0,(1 if l==0 else .33-.035*l)*(smooth((69-t)/3) if t<100 else 1))
    ctx.disable(gl.DEPTH_TEST)
    ctx.copy_framebuffer(resolved,target)
    tex.build_mipmaps()
    tex.use()
    out.use()
    opacity=0
    for start,end,cap in captions:
        if start<=t<=end:
            cap.use(1)
            opacity=smooth(t-start)*smooth(end-t)
    post['opacity']=opacity
    post['fade']=smooth(t/2)*smooth((180-t)/2)
    postva.render(vertices=3)
    return out.read(components=3)
if __name__=='__main__':
    if 'preview' in sys.argv:
        sheet=Image.new('RGB',(1440,1350))
        for i,t in enumerate([6,18,32,43,54,61,67,77,95,105,124,135,145,158,174]):
            pic=Image.frombytes('RGB',(W,H),frame(t)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            sheet.paste(pic.resize((480,270)),(480*(i%3),270*(i//3)))
        sheet.save('preview.jpg',quality=94)
    else:
        proc=subprocess.Popen(['ffmpeg','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(fps),'-i','-','-i','score.wav','-vf','vflip','-c:v','libx264','-preset','veryfast','-b:v','3700k','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart','Somewhere-Beyond-the-Sun.mp4'],stdin=subprocess.PIPE)
        start=time.time()
        for i in range(180*fps):
            proc.stdin.write(frame(i/fps))
            if i%240==0:print(i,round(time.time()-start,1),flush=True)
        proc.stdin.close()
        sys.exit(proc.wait())


