"""Small modelling kit on Blender: soft shapes, tubes, fur, eyes, lights, a sprite camera."""
import bpy, math, os, random
import numpy as np
from mathutils import Vector, Matrix, Euler, noise
def reset(px=420, samples=24):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s=bpy.context.scene;s.render.engine='CYCLES';c=s.cycles;c.samples=samples;c.use_denoising=True;c.use_adaptive_sampling=True;c.adaptive_threshold=.03
    c.max_bounces=5;c.transparent_max_bounces=4;s.render.film_transparent=True;s.render.resolution_x=s.render.resolution_y=px;s.render.use_persistent_data=True;c.use_denoising=False;c.use_adaptive_sampling=False
    s.view_settings.view_transform='Standard';s.view_settings.look='None';s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGBA'
    w=bpy.data.worlds.new("w");s.world=w;w.use_nodes=True;bg=w.node_tree.nodes.get("Background") or w.node_tree.nodes.new("ShaderNodeBackground")
    o=w.node_tree.nodes.get("World Output") or w.node_tree.nodes.new("ShaderNodeOutputWorld");w.node_tree.links.new(bg.outputs[0],o.inputs[0])
    bg.inputs[0].default_value=(.62,.74,.95,1);bg.inputs[1].default_value=.68
    def area(loc,size,power,col,at=(0,0,1)):
        l=bpy.data.lights.new("a","AREA");l.size=size;l.energy=power;l.color=col;ob=bpy.data.objects.new("a",l);s.collection.objects.link(ob);ob.location=loc
        ob.rotation_euler=(Vector(at)-Vector(loc)).to_track_quat('-Z','Y').to_euler()
    area((-3.2,-4.2,5),2.2,450,(1,.93,.82));area((4.5,-2.5,1.6),3,130,(.7,.82,1));area((2.6,4,4.2),1.6,500,(1,.88,.72));area((-3.5,3.5,2.6),1.6,200,(.6,.8,1))
    cam=bpy.data.cameras.new("c");cam.type='ORTHO';cam.ortho_scale=3.0;co=bpy.data.objects.new("c",cam);s.collection.objects.link(co);co.location=(0,-10,2.3);co.rotation_euler=(Vector((0,0,1.18))-Vector(co.location)).to_track_quat('-Z','Y').to_euler();s.camera=co
    return s
def lin(h):
    h=h.lstrip('#');return tuple(((c/12.92) if c<=.04045 else ((c+.055)/1.055)**2.4) for c in (int(h[i:i+2],16)/255 for i in(0,2,4)))
# Matte and a little muted (the streamer asked for no shine): only the eyes still catch the light.
MOST=int(os.environ.get("MOST","5"))  # (a corner a pixel at 75 pixels a unit)
WET=("eye","gl","lm")
DULL,DIM=float(os.environ.get("DULL",".90")),float(os.environ.get("DIM",".95"))
def soften(c):
    top=max(c);return tuple((top+(v-top)*DULL)*DIM for v in c)
REAL=bool(os.environ.get("REAL"))  # (user 2026-12-23 "could we use a real looking fruits") real surfaces, no ink
SURF={"rough":float(os.environ.get("ROUGH",".32")),"coat":float(os.environ.get("COAT",".5")),"sss":float(os.environ.get("SSS",".12")),
      "bump":float(os.environ.get("BUMP",".06")),"bscale":float(os.environ.get("BSCALE","70"))}
def real(name,col=None,attr=False,emit=0):
    m=bpy.data.materials.new(name);m.use_nodes=True;nt=m.node_tree;b=next(n for n in nt.nodes if n.type=='BSDF_PRINCIPLED')
    if col: b.inputs['Base Color'].default_value=(*lin(col),1)
    if attr:
        a=nt.nodes.new('ShaderNodeAttribute');a.attribute_name='tint';nt.links.new(a.outputs['Color'],b.inputs['Base Color'])
        if SURF["sss"]: nt.links.new(a.outputs['Color'],b.inputs['Subsurface Radius'])
    b.inputs['Roughness'].default_value=SURF["rough"];b.inputs['Coat Weight'].default_value=SURF["coat"];b.inputs['Coat Roughness'].default_value=.15
    b.inputs['Subsurface Weight'].default_value=SURF["sss"];b.inputs['Subsurface Scale'].default_value=.05
    if emit: b.inputs['Emission Color'].default_value=(*lin(col or "#ffffff"),1);b.inputs['Emission Strength'].default_value=emit
    if SURF["bump"]:
        n=nt.nodes.new('ShaderNodeTexNoise');n.inputs['Scale'].default_value=SURF["bscale"];n.inputs['Detail'].default_value=8;u=nt.nodes.new('ShaderNodeBump');u.inputs['Strength'].default_value=SURF["bump"];u.inputs['Distance'].default_value=.01
        tc=nt.nodes.new('ShaderNodeTexCoord');nt.links.new(tc.outputs['Object'],n.inputs['Vector']);nt.links.new(n.outputs[0],u.inputs['Height']);nt.links.new(u.outputs[0],b.inputs['Normal'])
    return m
def mat(name,col=None,rough=.55,sss=0.0,coat=0.0,sheen=0.0,attr=False,bump=0,bscale=30,emit=0):
    if REAL and name not in ("eye","glint"): return real(name,col,attr,emit)
    if name!='gl': return cel(name,col,attr,emit)
    wet=name in WET
    if not wet: rough,coat,sss=1.0,0.0,0.0
    m=bpy.data.materials.new(name);m.use_nodes=True;nt=m.node_tree;b=next(n for n in nt.nodes if n.type=='BSDF_PRINCIPLED')
    if col: b.inputs['Base Color'].default_value=(*(lin(col) if wet else soften(lin(col))),1)
    if not wet: b.inputs['Specular IOR Level'].default_value=0
    b.inputs['Roughness'].default_value=rough;b.inputs['Coat Weight'].default_value=coat;b.inputs['Coat Roughness'].default_value=.08;b.inputs['Sheen Weight'].default_value=sheen
    if sss: b.inputs['Subsurface Weight'].default_value=sss;b.inputs['Subsurface Radius'].default_value=(.12,.05,.03);b.inputs['Subsurface Scale'].default_value=.6
    if emit: b.inputs['Emission Color'].default_value=(*lin(col),1);b.inputs['Emission Strength'].default_value=emit
    if attr:
        a=nt.nodes.new('ShaderNodeAttribute');a.attribute_name='tint';
        if wet: nt.links.new(a.outputs['Color'],b.inputs['Base Color'])
        else:
            h=nt.nodes.new('ShaderNodeHueSaturation');h.inputs['Saturation'].default_value=DULL;h.inputs['Value'].default_value=DIM
            nt.links.new(a.outputs['Color'],h.inputs['Color']);nt.links.new(h.outputs['Color'],b.inputs['Base Color'])
    if bump:
        n=nt.nodes.new('ShaderNodeTexNoise');n.inputs['Scale'].default_value=bscale;n.inputs['Detail'].default_value=4;u=nt.nodes.new('ShaderNodeBump');u.inputs['Strength'].default_value=bump;u.inputs['Distance'].default_value=.03
        tc=nt.nodes.new('ShaderNodeTexCoord');nt.links.new(tc.outputs['Object'],n.inputs['Vector']);nt.links.new(n.outputs[0],u.inputs['Height']);nt.links.new(u.outputs[0],b.inputs['Normal'])
    return m
def cel(name,col=None,attr=False,lit=0.0):
    """Flat cartoon paint, like a hand-coloured film frame: the colour, one soft-edged shadow tone, a thin lit edge."""
    m=bpy.data.materials.new(name);m.use_nodes=True;nt=m.node_tree;nt.nodes.clear();N=nt.nodes.new;L=nt.links.new
    out,em,geo,dot,ramp=N("ShaderNodeOutputMaterial"),N("ShaderNodeEmission"),N("ShaderNodeNewGeometry"),N("ShaderNodeVectorMath"),N("ShaderNodeMapRange")
    dot.operation="DOT_PRODUCT";dot.inputs[1].default_value=SUN;L(geo.outputs["Normal"],dot.inputs[0])
    ramp.inputs["From Min"].default_value,ramp.inputs["From Max"].default_value=TURN-.035,TURN+.035
    L(dot.outputs["Value"],ramp.inputs["Value"])
    if attr:
        a=N("ShaderNodeAttribute");a.attribute_name="tint";src=a.outputs["Color"]
    else:
        a=N("ShaderNodeRGB");a.outputs[0].default_value=(*lin(col or "#ffffff"),1);src=a.outputs[0]
    h=N("ShaderNodeHueSaturation");h.inputs["Saturation"].default_value=DULL;h.inputs["Value"].default_value=DIM;L(src,h.inputs["Color"])
    dark=N("ShaderNodeMix");dark.data_type="RGBA";dark.blend_type="MULTIPLY";dark.inputs["Factor"].default_value=1
    L(h.outputs["Color"],dark.inputs["A"]);dark.inputs["B"].default_value=(*SHADE,1)
    both=N("ShaderNodeMix");both.data_type="RGBA";L(ramp.outputs["Result"],both.inputs["Factor"]);L(dark.outputs["Result"],both.inputs["A"]);L(h.outputs["Color"],both.inputs["B"])
    if lit: both.inputs["A"].default_value=(1,1,1,1);L(h.outputs["Color"],both.inputs["A"])
    L(both.outputs["Result"],em.inputs[0]);L(em.outputs[0],out.inputs[0]);return m
SUN=tuple(Vector((-.42,-.55,.72)).normalized());TURN=.10;SHADE=(.50,.47,.62)
def bone(name,parent=None,loc=(0,0,0)):
    o=bpy.data.objects.new(name,None);bpy.context.scene.collection.objects.link(o);o.parent=parent;o.location=loc;o.rotation_mode='XYZ';o["rest"]=list(loc);return o
def mesh(name,parent,vs,fs,m,smooth=True,tint=None,sub=0):
    me=bpy.data.meshes.new(name);me.from_pydata([tuple(v) for v in vs],[],fs);me.update();o=bpy.data.objects.new(name,me);bpy.context.scene.collection.objects.link(o);o.parent=parent
    if smooth: me.polygons.foreach_set("use_smooth",[True]*len(me.polygons))
    me.materials.append(m)
    if tint:
        a=me.color_attributes.new("tint","FLOAT_COLOR","POINT")
        for i,v in enumerate(me.vertices): a.data[i].color=(*tint(v.co,v.normal),1)
    if sub: d=o.modifiers.new("s","SUBSURF");d.levels=d.render_levels=sub
    return o
import bmesh
def ball(name,parent,loc,r,m,shape=None,det=5,tint=None):
    """An ellipsoid of radii r, pushed about by shape(unit direction, point) -> point."""
    det=min(det,MOST);bm=bmesh.new();bmesh.ops.create_icosphere(bm,subdivisions=det,radius=1);bm.verts.ensure_lookup_table()
    vs=[]
    for v in bm.verts:
        n=v.co.normalized();p=Vector((n.x*r[0],n.y*r[1],n.z*r[2]))
        if shape: p=shape(n,p)
        vs.append(p+Vector(loc))
    fs=[[v.index for v in f.verts] for f in bm.faces];bm.free();return mesh(name,parent,vs,fs,m,tint=tint)
def spline(ps,n):
    ps=[Vector(p) for p in ps];e=[2*ps[0]-ps[1]]+ps+[2*ps[-1]-ps[-2]];out=[]
    for k in range(n+1):
        t=k/n*(len(ps)-1);i=min(int(t),len(ps)-2);u=t-i;a,b,c,d=e[i:i+4]
        out.append(.5*((2*b)+(c-a)*u+(2*a-5*b+4*c-d)*u*u+(3*b-a-3*c+d)*u**3))
    return out
def tube(name,parent,ps,rs,m,n=28,seg=20,tint=None,flat=1.0):
    """A soft limb through points ps, radii rs along it (interpolated), round ends."""
    c=spline(ps,n);R=np.interp(np.linspace(0,1,n+1),np.linspace(0,1,len(rs)),rs);vs=[];fs=[];up=Vector((0,1,.001))
    cent=[];rad=[]
    t0=(c[1]-c[0]).normalized();t1=(c[-1]-c[-2]).normalized()
    for a in (0,.35,.7): cent.append(c[0]-t0*R[0]*math.cos(a*math.pi/2+.02));rad.append(R[0]*math.sin(a*math.pi/2+.02))
    cent+=c;rad+=list(R)
    for a in (.7,.35,0): cent.append(c[-1]+t1*R[-1]*math.cos(a*math.pi/2+.02));rad.append(R[-1]*math.sin(a*math.pi/2+.02))
    for i,p in enumerate(cent):
        t=(cent[min(i+1,len(cent)-1)]-cent[max(i-1,0)]).normalized();x=t.cross(up)
        if x.length<.05:x=t.cross(Vector((1,0,0)))
        x.normalize();y=t.cross(x);up=-y
        for s in range(seg):
            a=s/seg*math.tau;vs.append(p+x*math.cos(a)*rad[i]+y*math.sin(a)*rad[i]*flat)
    for i in range(len(cent)-1):
        for s in range(seg): fs.append([i*seg+s,i*seg+(s+1)%seg,(i+1)*seg+(s+1)%seg,(i+1)*seg+s])
    fs.append(list(range(seg))[::-1]);fs.append([(len(cent)-1)*seg+s for s in range(seg)])
    return mesh(name,parent,vs,fs,m,tint=tint)
def fur(o,count,length,colour,comb=(0,0,-1),lay=.6,thick=.007,rough=.6,seed=1,keep=None,curl=.25,pts=5,vary=.36):
    """Hair on o: colour(point)->hex or linear rgb; comb: which way it lies; keep(point)->0..1 length share."""
    rnd=np.random.default_rng(seed);me=o.data;me.calc_loop_triangles();V=np.array([v.co for v in me.vertices]);N=np.array([v.normal for v in me.vertices])
    T=np.array([t.vertices for t in me.loop_triangles]);A=V[T];ar=np.linalg.norm(np.cross(A[:,1]-A[:,0],A[:,2]-A[:,0]),axis=1);k=rnd.choice(len(T),count,p=ar/ar.sum())
    u=np.sqrt(rnd.random(count));v=rnd.random(count);w=np.stack([1-u,u*(1-v),u*v],1);P=(A[k]*w[...,None]).sum(1);n=(N[T[k]]*w[...,None]).sum(1);n/=np.linalg.norm(n,axis=1)[:,None]
    L=np.ones(count)*length
    if keep: L*=np.array([keep(p) for p in P])
    ok=L>length*.05;P,n,L=P[ok],n[ok],L[ok]*(.65+.5*rnd.random(ok.sum()));c=len(P)
    cb=np.array([comb(p) for p in P]) if callable(comb) else np.tile(np.array(comb,float),(c,1))
    cb=cb-(cb*n).sum(1)[:,None]*n;cb/=np.linalg.norm(cb,axis=1)[:,None]+1e-6
    cl=np.array([noise.noise_vector(Vector(p)*9) for p in P])*curl   # clumps
    d0=n*(1-lay*.6)+cb*lay*.6+cl*.5;d0/=np.linalg.norm(d0,axis=1)[:,None]
    d1=n*(1-lay)*.5+cb*lay+cl+rnd.normal(0,.08,(c,3));d1/=np.linalg.norm(d1,axis=1)[:,None]
    ts=np.linspace(0,1,pts);pos=np.stack([P-n*.006+(d0*(t-t*t*.5)[...,None]+d1*(t*t*.5))*L[:,None] for t in ts],1) if False else np.stack([P-n*.006+(d0*(t-t*t*.5)+d1*(t*t*.5))*L[:,None]*1.0 for t in ts],1)
    h=bpy.data.hair_curves.new(o.name+"fur");h.add_curves([pts]*c);h.points.foreach_set("position",pos.reshape(-1).astype(np.float32))
    r=np.tile(thick*(1-ts*.85),(c,1)).reshape(-1).astype(np.float32)
    at=h.attributes.get("radius") or h.attributes.new("radius","FLOAT","POINT");at.data.foreach_set("value",r)
    col=np.ones((c,4),np.float32)
    for i,p in enumerate(P):
        q=colour(Vector(p));col[i,:3]=lin(q) if isinstance(q,str) else q
    col[:,:3]*=(1-vary/2+vary*rnd.random(c))[:,None]
    a=h.attributes.new("tint","FLOAT_COLOR","CURVE");a.data.foreach_set("color",col.reshape(-1))
    m=mat(o.name+"furm",rough=rough,attr=True,sheen=.25);h.materials.append(m)
    f=bpy.data.objects.new(o.name+"fur",h);bpy.context.scene.collection.objects.link(f);f.parent=o;return f
def mix(a,b,t):
    a=lin(a) if isinstance(a,str) else a;b=lin(b) if isinstance(b,str) else b;t=max(0,min(1,t));return tuple(x+(y-x)*t for x,y in zip(a,b))
def step(a,b,x): t=max(0,min(1,(x-a)/(b-a)));return t*t*(3-2*t)
def eye(parent,loc,r,iris="#5a3218",look=(0,-1,0)):
    """A big glossy eye: dark, a warm iris at the bottom, two lights in it."""
    b=bone("eye",parent,loc)
    def tint(p,n):
        q=Vector(p)/r;f=-q.y;d=math.hypot(q.x,q.z)
        if d>.93 : return lin("#0d0808")
        base=mix("#0b0606",iris,step(.40,.62,d)*(.35+.65*step(.35,-.7,q.z)));return mix(base,"#080404",step(.80,.92,d))
    ball("eb",b,(0,0,0),(r,r*.62,r*1.12),mat("eye",rough=.12,coat=1,attr=True),det=5,tint=tint)
    g=mat("glint","#ffffff",emit=1.6);ball("g1",b,(-r*.30,-r*.56,r*.42),(r*.25,r*.08,r*.27),g,det=3);ball("g2",b,(r*.32,-r*.55,-r*.36),(r*.11,r*.05,r*.11),g,det=3)
    return b
def shoot(path):
    bpy.context.scene.render.filepath=path;bpy.ops.render.render(write_still=True)
