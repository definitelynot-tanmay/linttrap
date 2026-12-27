"""Render the page's pictures with Blender (pip install bpy==4.5.18, Python 3.11).
usage: python render_art.py lit.json out_dir [--scale 1.0] [--samples 96] [scene ...]
lit.json says which of the dangerous changes each linter spotted, in the order the page lists them, and who spotted the example under "Ask"; build_page.py writes it."""
import bpy, json, math, random, sys
from mathutils import Vector
args = sys.argv[1:]; opt = {k: float(args.pop(args.index(k) + 1)) for k in ("--scale", "--samples") if k in args}; args = [a for a in args if not a.startswith("--")]
LIT, OUT, want = json.load(open(args[0])), args[1], args[2:]; ASK = LIT.pop("ask")
R = math.radians

def reset(bg=(.80, .84, .95), power=1.0):
    bpy.ops.wm.read_factory_settings(use_empty=True); s = bpy.context.scene
    s.render.engine = "CYCLES"; c = s.cycles; c.device = "CPU"; c.samples = int(opt.get("--samples", 96)); c.use_denoising = True; c.max_bounces = 10; c.caustics_reflective = c.caustics_refractive = False
    s.view_settings.view_transform = "Khronos PBR Neutral"; s.view_settings.exposure = -.12
    w = s.world = bpy.data.worlds.new("w"); w.use_nodes = True; w.node_tree.nodes["Background"].inputs[0].default_value = (*bg, 1); w.node_tree.nodes["Background"].inputs[1].default_value = .42 * power
    return s
def mat(name, color, rough=.5, emit=0, glass=0, coat=0, metal=0):
    m = bpy.data.materials.get(name)
    if m: return m
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes["Principled BSDF"].inputs
    b["Base Color"].default_value = (*color, 1); b["Roughness"].default_value = rough; b["Transmission Weight"].default_value = glass; b["Coat Weight"].default_value = coat; b["Metallic"].default_value = metal; b["IOR"].default_value = 1.35 if glass else 1.45
    if emit: b["Emission Color"].default_value = (*color, 1); b["Emission Strength"].default_value = emit
    return m
clay = lambda: mat("clay", (.70, .73, .86), .42, coat=.25)
pale = lambda: mat("pale", (.86, .88, .95), .5)
ground = lambda: mat("ground", (.60, .65, .83), .55)
slate = lambda: mat("slate", (.07, .09, .20), .38, coat=.4)
dusk = lambda: mat("dusk", (.27, .33, .55), .4, coat=.3)
glass = lambda: mat("glass", (.80, .82, 1.0), .08, glass=1)
frost = lambda: mat("frost", (.78, .80, .98), .32, glass=1)
glow = lambda: mat("glow", (1.0, .46, .10), .35, emit=1.35)
soft = lambda: mat("soft", (1.0, .60, .24), .4, emit=.42)

def box(x, y, z, sx, sy, sz, m, r=.08, rot=(0, 0, 0)):   # centred on x, y; z is its underside
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z + sz / 2), rotation=rot); o = bpy.context.object; o.scale = (sx, sy, sz); bpy.ops.object.transform_apply(location=False, rotation=False)
    b = o.modifiers.new("b", "BEVEL"); b.width = min(r, sx * .49, sy * .49, sz * .49); b.segments = 8; bpy.ops.object.shade_smooth(); o.data.materials.append(m()); return o
def ball(x, y, z, r, m):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=(x, y, z + r), segments=72, ring_count=36); bpy.ops.object.shade_smooth(); o = bpy.context.object; o.data.materials.append(m()); return o
def disc(x, y, z, r, h, m, bevel=.1):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=(x, y, z + h / 2), vertices=128); o = bpy.context.object; b = o.modifiers.new("b", "BEVEL"); b.width = bevel; b.segments = 6; b.limit_method = "ANGLE"; bpy.ops.object.shade_smooth_by_angle(angle=R(40)); o.data.materials.append(m()); return o
def ring(x, y, z, r, t, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=t, location=(x, y, z), rotation=rot, major_segments=96, minor_segments=32); bpy.ops.object.shade_smooth(); o = bpy.context.object; o.data.materials.append(m()); return o
def area(loc, at, size, power, color=(1, 1, 1)):
    l = bpy.data.lights.new("a", "AREA"); l.size = size; l.energy = power; l.color = color; o = bpy.data.objects.new("a", l); bpy.context.collection.objects.link(o); o.location = loc; o.rotation_euler = (Vector(at) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
def stage(cam, at, lens=55, floor=ground, focus=None, fstop=4):
    if floor: bpy.ops.mesh.primitive_plane_add(size=200); bpy.context.object.data.materials.append(floor())
    area((-7, -3, 9), at, 4, 760, (1, .93, .86)); area((8, 5, 6), at, 7, 420, (.72, .78, 1))
    c = bpy.data.cameras.new("c"); c.lens = lens; o = bpy.data.objects.new("c", c); bpy.context.collection.objects.link(o); o.location = cam; o.rotation_euler = (Vector(at) - Vector(cam)).to_track_quat("-Z", "Y").to_euler(); bpy.context.scene.camera = o
    c.dof.use_dof = True; c.dof.focus_distance = (Vector(focus or at) - Vector(cam)).length; c.dof.aperture_fstop = fstop
def cells(x, y, z, m, cols=(1.0, 1.9, 1.3), h=.2, d=.42, gap=.07, rot=0):   # one table row: three cells
    w = sum(cols) + gap * (len(cols) - 1); a = x - w / 2
    for c in cols: box(a + c / 2, y, z, c, d, h, m, .07); a += c + gap

def rewrite():   # every row is copied from the old table to a new one
    for r in range(9):
        y = 2.3 - r * .54
        if r > 3: cells(-2.75, y, .12, dusk)
        if r < 2: cells(2.75, y, .12, soft)
    for k, (x, y, z) in enumerate([(-2.0, .25, .75), (1.0, -.95, 1.5)]): cells(x, y, z, soft if k else glow)
    box(-2.75, .14, 0, 4.75, 5.3, .1, clay, .05); box(2.75, .14, 0, 4.75, 5.3, .1, clay, .05); stage((1.6, -9.4, 10.8), (0, -.1, .1), 46, fstop=2.8)
def scan():   # a light passes over every row
    for r in range(13):
        y = 3.6 - r * .56; lit = r == 6; cells(0, y, .12, glow if lit else soft if r in (5,) else clay if r < 6 else dusk, (1.2, 2.3, 1.6, 1.2))
    box(0, .24, 0, 7, 7.7, .1, pale, .05); box(0, .24, .75, 7.6, .16, .16, glass, .07); stage((-5.6, -7.2, 4.6), (.1, .1, .1), 60, fstop=2.2, focus=(0, .24, .2))
def queue():   # writers wait behind a locked table
    box(0, 2.0, 0, 4.4, 2.6, .5, clay, .12); box(0, .55, .0, 1.5, .55, 1.25, slate, .2); ring(0, .55, 1.3, .46, .13, clay, (R(90), 0, 0)); ball(0, .2, .55, .12, glow)
    for k in range(7): ball([0, .12, -.1, .08, -.05, .15, 0][k], -.75 - k * 1.02, 0, .4, soft if k == 0 else [dusk, pale, clay][k % 3])
    stage((5.4, -6.6, 3.9), (0, -.9, .5), 48, fstop=2.8, focus=(0, 0, .6))
def tray(tool):   # the dangerous changes, lit where this linter warned
    def go():
        v = LIT[tool]; assert len(v) == 28   # 4 x 7 tiles
        box(0, 0, 0, 4.9, 8.3, .55, dusk, .3); box(0, 0, .30, 4.5, 7.9, .27, slate, .2)
        for i, s in enumerate(v):
            x, y = -1.62 + (i % 4) * 1.08, 3.24 - (i // 4) * 1.08
            box(x, y, .5, .86, .86, .3, {"yes": glow, "partly": soft, "no": frost}[s] if s != "no" else dusk, .22)
        stage((-1.7, -8.6, 14.6), (0, -.1, .3), 58, fstop=5.6)
    return go
def write():   # odd pieces put together at random
    random.seed(4); kinds = [clay, dusk, pale, frost, slate, soft]
    for k in range(46):
        a = k * 2.399963; r = .62 * math.sqrt(k); x, y = r * math.cos(a), r * math.sin(a); m = glow if k == 5 else random.choice(kinds); t = random.random(); h = random.uniform(.3, 1.5)
        if t < .5: box(x, y, 0, .82, .82, h, m, .12, (0, 0, random.uniform(-.3, .3)))
        elif t < .8: disc(x, y, 0, .43, h, m)
        else: ball(x, y, 0, .44, m)
    stage((-3.5, -9.5, 6.6), (0, -.2, .3), 62, fstop=2.8)
def run():   # the database under test
    for k in range(3): disc(0, 0, k * 1.02, 1.9, .82, [dusk, clay, clay][k], .16); disc(0, 0, k * 1.02 + .8, 1.72, .24, glow if k < 2 else clay, .03)
    ring(0, 0, 1.5, 2.9, .05, soft, (R(14), R(-10), 0))
    for a, m in ((20, frost), (150, slate), (265, soft)): ball(2.9 * math.cos(R(a)), 2.9 * math.sin(R(a)), 1.2, .28, m)
    stage((-4.2, -11.8, 6.4), (0, 0, 1.3), 48, fstop=4)
def ask():   # one opinion per linter on one change, lit where the linter saw it
    cells(0, 0, .02, glow, (.7, 1.3, .9), .22, .5)
    step = 7.6 / len(ASK)
    for k, a in enumerate(ASK): x = (k - (len(ASK) - 1) / 2) * step; y = 1.75 - .24 * abs(x); ball(x, y, 0, step * .41, soft if a else frost); disc(x, y, 0, step * .49, .1, clay, .04)
    stage((.5, -13.6, 6.0), (.42, .7, .45), 50, fstop=2.8, focus=(0, .4, .5))
def shrink():   # the same example, cut down until only what matters is left
    x = -4.0
    for k, s in enumerate((2.2, 1.55, 1.08, .74, .48, .3)): box(x + s / 2, .0, 0, s, s, s, [dusk, dusk, clay, frost, soft, glow][k], .12 * s ** .6, (0, 0, R(18))); x += s * 1.12 + .28
    stage((2.6, -12.2, 5.0), (.75, 0, .55), 44, fstop=2.8, focus=(1.6, 0, .4))
def table_twin(slow):
    def go():
        random.seed(2); box(0, .3, 0, 6.2, 6.1, .16, clay, .06)
        for r in range(9):
            y = 2.2 - r * .55; lift = .2 + (random.uniform(.25, 1.35) if slow else 0); cells(random.uniform(-.25, .25) if slow else 0, y, lift, (glow if r % 3 == 1 else soft) if slow else dusk, (1.1, 2.4, 1.7))
        if not slow: box(-2.12, 2.86, .2, 1.1, .5, .3, glow, .1)
        stage((-4.6, -9.6, 6.6), (.1, -.1, .45), 50, fstop=4)
    return go
SCENES = {"rewrite": (rewrite, 1100, 900), "scan": (scan, 900, 560), "queue": (queue, 900, 560), "write": (write, 1100, 620), "run": (run, 1100, 620), "ask": (ask, 1100, 620), "shrink": (shrink, 1100, 620), "quick": (table_twin(False), 1000, 700), "slow": (table_twin(True), 1000, 700), **{f"tray-{t.lower()}": (tray(t), 760, 940) for t in LIT}}
for name, (scene, w, h) in SCENES.items():
    if want and name not in want: continue
    s = reset(); scene(); s.render.resolution_x, s.render.resolution_y = w, h; s.render.resolution_percentage = int(100 * opt.get("--scale", 1)); s.render.image_settings.file_format = "WEBP"; s.render.image_settings.color_mode = "RGB"; s.render.image_settings.quality = 84; s.render.filepath = f"{OUT}/{name}.webp"; bpy.ops.render.render(write_still=True); print("rendered", name, flush=True)
