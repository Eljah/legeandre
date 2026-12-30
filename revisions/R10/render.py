"""Blender headless render of CAD triangles only. blender -b -t 4 -P render.py -- DIR [view...]"""
import bpy,math,json,sys
from mathutils import Vector
from pathlib import Path
args=sys.argv[sys.argv.index('--')+1:]
folder=Path(args[0]);dataset=json.loads((folder/'meshes.json').read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.render.engine='CYCLES'
scene.cycles.samples=5
scene.cycles.max_bounces=3
scene.cycles.use_denoising=False
scene.cycles.use_adaptive_sampling=True
scene.render.resolution_x=1560
scene.render.resolution_y=1080
scene.render.resolution_percentage=72
scene.render.image_settings.file_format='PNG'
scene.view_settings.view_transform='AgX'
scene.view_settings.look='AgX - Medium High Contrast'
world=bpy.data.worlds.new('Studio');scene.world=world;world.use_nodes=True
world.node_tree.nodes['Background'].inputs[0].default_value=(.88,.86,.82,1)
world.node_tree.nodes['Background'].inputs[1].default_value=.78
def material(name,hexcode,cloth=False):
    mat=bpy.data.materials.new(name);mat.use_nodes=True
    nodes=mat.node_tree.nodes;links=mat.node_tree.links
    bs=nodes.get('Principled BSDF')
    rgb=[(int(hexcode[k:k+2],16)/255)**2.2 for k in [0,2,4]]
    bs.inputs['Base Color'].default_value=(*rgb,1)
    bs.inputs['Roughness'].default_value=.87 if cloth else .54
    if cloth:
        bs.inputs['Sheen Weight'].default_value=.21
        noise=nodes.new('ShaderNodeTexNoise');noise.inputs['Scale'].default_value=225
        noise.inputs['Detail'].default_value=2.
        bump=nodes.new('ShaderNodeBump');bump.inputs['Strength'].default_value=.23
        bump.inputs['Distance'].default_value=.0016
        coord=nodes.new('ShaderNodeTexCoord')
        links.new(coord.outputs['Object'],noise.inputs['Vector'])
        links.new(noise.outputs[0],bump.inputs['Height'])
        links.new(bump.outputs[0],bs.inputs['Normal'])
    return mat
colors={k:material(k,v,k in ('base','sole','back','roll_R','roll_L','mat','hood','wrap','quilt','toe','keyboard','flap')) for k,v in dataset['colors'].items()}
def aim(obj,p):
    obj.rotation_euler=(Vector(p)-obj.location).to_track_quat('-Z','Y').to_euler()
def lamp(x,y,z,e,size):
    b=bpy.data.lights.new('softbox','AREA')
    b.energy=e;b.shape='DISK';b.size=size
    o=bpy.data.objects.new('box',b);scene.collection.objects.link(o);o.location=(x,y,z);aim(o,(1.2,0,.4))
lamp(3.,-2.8,4.5,260,3.5);lamp(-1,1.5,3.5,135,3.5);lamp(3.2,3.8,2,95,3)
bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-.001))
bpy.context.object.data.materials.append(material('paper','ECE6DA'))
camera=bpy.data.cameras.new('axon');camera.type='ORTHO'
cam=bpy.data.objects.new('camera',camera);scene.collection.objects.link(cam);scene.camera=cam
import bmesh
def make(r):
    mesh=bpy.data.meshes.new(r['id'])
    mesh.from_pydata([[v*.001 for v in p] for p in r['vertices_mm']],[],r['faces'])
    mesh.update();bm=bmesh.new();bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm,verts=bm.verts[:],dist=1e-6)
    bmesh.ops.recalc_face_normals(bm,faces=bm.faces[:])
    for e in bm.edges:e.smooth=e.calc_face_angle(2)<.43
    for f in bm.faces:f.smooth=True
    bm.to_mesh(mesh);bm.free()
    o=bpy.data.objects.new(r['id'],mesh);scene.collection.objects.link(o);o.data.materials.append(colors[r['group']])
    return o
fixed=[(make(r),r['group']) for r in dataset['parts']]
raised=make(dataset['flap_up'])
people={}
for key in args[1:] or dataset['states']:
    view=dataset['states'][key];name=view['pose']
    large=key in ('work','closed','sit','core')
    scene.cycles.samples=6 if large else 3;scene.render.resolution_percentage=78 if large else 55
    if name not in people:people[name]=[make(r) for r in dataset['poses'][name]]
    for k,group in people.items():
        for o in group:o.hide_render=k!=name or not view['occupied']
    raised.hide_render=key!='work'
    for o,g in fixed:
        o.hide_render=(key=='work' and g=='flap') or g in view['omit'] or g in ['heater','service']
        o.location=(0,-dataset['travel_mm']*.001*view['slide'] if g in dataset['moving'] else 0,0)
    target=(1.24,0,.56);scale=3.04;direction=(3.5,4.9,2.85)
    if key in ('sit','core'):target=(1.28,0,.42);scale=2.86;direction=(3.35,3.7,3.95)
    if key=='work':direction=(3.5,4.4,4.05);scale=3.28
    if key=='closed':direction=(3.2,5,2.65)
    if key=='park':target=(1.26,-.3,.48);scale=3.35;direction=(3,5,3.65)
    if key in ('open','release','turn','second','edge','brace','kneel','rise','stand'):
        target=(1.26,.25,.48);scale=4.05;direction=(4.3,1.8,3.85)
        if key in ('kneel','rise','stand'):target=(1.26,.36,.74);scale=4.65
    cam.location=Vector(target)+Vector(direction);aim(cam,target);camera.ortho_scale=scale
    scene.render.filepath=str((folder/'views'/(key+'.png')).resolve())
    bpy.ops.render.render(write_still=True)
