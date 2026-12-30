"""P2 geometry, dimensions in mm. No material or load model."""
from functools import lru_cache
import ctypes as C
from ctypes.util import find_library
import numpy as np
from scipy.sparse import coo_matrix, bmat
from scipy.sparse.linalg import spsolve

try:
    from shapely.geometry import Polygon
except ImportError:
    Polygon = None


@lru_cache(maxsize=1)
def geos():
    """Minimal C interface to the system GEOS for hosts without Shapely."""
    lib = C.CDLL(find_library('geos_c') or 'libgeos_c.so.1')
    ptr, num, dbl = C.c_void_p, C.c_int, C.c_double
    for name, ret, args in [
        ('initGEOS', None, [ptr, ptr]),
        ('GEOSGeomFromWKT', ptr, [C.c_char_p]),
        ('GEOSisValid', C.c_byte, [ptr]),
        ('GEOSBufferWithStyle', ptr, [ptr, dbl, num, num, num, dbl]),
        ('GEOSGeomTypeId', num, [ptr]),
        ('GEOSGetNumInteriorRings', num, [ptr]),
        ('GEOSGetExteriorRing', ptr, [ptr]),
        ('GEOSGeom_getCoordSeq', ptr, [ptr]),
        ('GEOSCoordSeq_getSize', num, [ptr, C.POINTER(C.c_uint)]),
        ('GEOSCoordSeq_getXY', num, [ptr, C.c_uint, C.POINTER(dbl), C.POINTER(dbl)]),
        ('GEOSGeom_destroy', None, [ptr]),
    ]:
        f = getattr(lib, name)
        f.argtypes, f.restype = args, ret
    lib.initGEOS(None, None)
    return lib


def allowance(uv, width):
    """Closed rings are stored without a duplicate endpoint."""
    if not np.isfinite(uv).all() or width < 0:
        raise ValueError('Non-finite UV or negative allowance')
    if Polygon is not None:
        p = Polygon(uv)
        if not p.is_valid:
            raise ValueError('SEW self-intersection')
        cut = p.buffer(width, join_style=2, mitre_limit=3.) if width else p
        if cut.geom_type != 'Polygon' or not cut.is_valid or cut.interiors:
            raise ValueError('Invalid CUT')
        return np.array(cut.exterior.coords)[:-1]
    lib = geos()
    wkt = 'POLYGON ((' + ','.join(f'{x:.17g} {y:.17g}' for x, y in np.vstack((uv, uv[:1]))) + '))'
    p = lib.GEOSGeomFromWKT(wkt.encode('ascii'))
    cut = None
    try:
        if not p or lib.GEOSisValid(p) != 1:
            raise ValueError('SEW self-intersection')
        if width == 0:
            return uv.copy()
        cut = lib.GEOSBufferWithStyle(p, width, 8, 1, 2, 3.)
        if not cut or lib.GEOSGeomTypeId(cut) != 3 or lib.GEOSisValid(cut) != 1 or lib.GEOSGetNumInteriorRings(cut):
            raise ValueError('Invalid CUT')
        seq = lib.GEOSGeom_getCoordSeq(lib.GEOSGetExteriorRing(cut))
        n, x, y = C.c_uint(), C.c_double(), C.c_double()
        if not seq or not lib.GEOSCoordSeq_getSize(seq, C.byref(n)):
            raise ValueError('No CUT vertices')
        points = []
        for i in range(n.value - 1):
            if not lib.GEOSCoordSeq_getXY(seq, i, C.byref(x), C.byref(y)):
                raise ValueError('Invalid CUT vertex')
            points.append((x.value, y.value))
        return np.array(points)
    finally:
        if cut:
            lib.GEOSGeom_destroy(cut)
        if p:
            lib.GEOSGeom_destroy(p)


def cells(shape):
    ids = np.arange(np.prod(shape)).reshape(shape)
    a, b, c, d = ids[:-1, :-1], ids[1:, :-1], ids[:-1, 1:], ids[1:, 1:]
    return np.stack([(a, b, c), (b, d, c)], axis=-1).reshape(3, -1).T


def rim(shape):
    ids = np.arange(np.prod(shape)).reshape(shape)
    return np.r_[ids[:-1, 0], ids[-1, :-1], ids[:0:-1, -1], ids[0, :0:-1]]


def unit(v):
    n = np.linalg.norm(v)
    if n < 1e-9:
        raise ValueError('Zero-length reference axis')
    return v/n


def oriented(uv):
    axis = uv[-1].mean(axis=0) - uv[0].mean(axis=0)
    if np.linalg.norm(axis) < 1e-6:
        axis = uv[1, 0] - uv[0, 0]
    c, s = unit(axis)
    return (uv - uv[0, 0]) @ np.array([[c, -s], [s, c]])


def flatten(g):
    """Least-squares conformal map with two pins and boundary-length normalization.

    Direct sparse factorization, no iteration limit. For a developable grid
    or a single triangular strip the intrinsic shape is preserved up to
    rounding. Distorted panels are split, never passed by edge checks alone.
    """
    shape = g.shape[:2]
    # Exact sweep of a fixed planar profile perpendicular to a straight axis.
    # Retain every station so the 2D rails and CAD vertices stay synchronized.
    axis = unit(g[-1, 0] - g[0, 0])
    dist = (g[:, 0] - g[0, 0]) @ axis
    if (np.allclose(g - g[:1], dist[:, None, None]*axis, atol=1e-8, rtol=0)
            and np.max(np.abs((g[0]-g[0, 0]) @ axis)) < 1e-8):
        s = np.r_[0., np.cumsum(np.linalg.norm(np.diff(g[0], axis=0), axis=1))]
        return np.stack(np.meshgrid(dist, s, indexing='ij'), axis=-1)
    verts = g.reshape(-1, 3)
    tri = cells(shape)
    p, q, r = verts[tri].transpose(1, 0, 2)
    e, f = q - p, r - p
    length = np.linalg.norm(e, axis=1)
    area2 = np.linalg.norm(np.cross(e, f), axis=1)
    if area2.min() < 1e-7:
        raise ValueError('Degenerate input triangle')
    x = (e*f).sum(axis=1)/length
    y = area2/length
    dx = np.stack((-1/length, 1/length, np.zeros_like(length)), axis=1)
    dy = np.stack((x/length-1, -x/length, np.ones_like(length)), axis=1) / y[:, None]
    n = len(verts)
    def op(coeff):
        return coo_matrix(((coeff*np.sqrt(area2)[:, None]).ravel(),
                           (np.arange(len(tri)).repeat(3), tri.ravel())), shape=(len(tri), n)).tocsr()
    X, Y = op(dx), op(dy)
    A = bmat([[X, -Y], [Y, X]], format='csr')
    j = (shape[0]-1)*shape[1]
    pin = [0, j, n, n+j]
    free = np.setdiff1d(np.arange(n*2), pin)
    uv = np.zeros(2*n)
    uv[j] = np.linalg.norm(np.diff(g[:, 0], axis=0), axis=1).sum()
    B, target = A[:, free], -(A @ uv)
    uv[free] = spsolve((B.T @ B).tocsc(), B.T @ target)
    uv = uv.reshape(2, n).T
    def border_length(points):
        b = points[rim(shape)]
        return np.linalg.norm(b-np.roll(b, 1, axis=0), axis=1).sum()
    uv *= border_length(verts) / border_length(uv)
    return oriented(uv.reshape(*shape, 2))


def metrics(g, uv):
    tri = cells(g.shape[:2])
    flat, model = uv.reshape(-1, 2)[tri], g.reshape(-1, 3)[tri]
    A = flat[:, 1:] - flat[:, :1]
    B = model[:, 1:] - model[:, :1]
    signed = np.linalg.det(A)
    if not (np.all(signed > 1e-7) or np.all(signed < -1e-7)):
        raise ValueError('Flipped or flat triangle')
    s = np.linalg.svd(np.linalg.solve(A, B), compute_uv=False)
    def sides(t):
        return np.linalg.norm(t - np.roll(t, 1, axis=1), axis=2)
    a, b = sides(flat), sides(model)
    return dict(triangles=len(tri), principal_pct=float(100*np.max(np.abs(s-1))),
                reverse_pct=float(100*np.max(np.abs(1/s-1))),
                edge_pct=float(np.max(np.abs(a/b-1))*100),
                flat_mm2=float(np.abs(signed).sum()/2))


def developed(g, width, limit=2., protected=()):
    """Conforming subdivisions with original vertices retained at every joint."""
    def recurse(chunk, i0, j0):
        shape = chunk.shape[:2]
        try:
            uv = flatten(chunk)
            score = metrics(chunk, uv)
            if max(score['principal_pct'], score['reverse_pct']) > limit:
                raise ValueError('Distortion')
            border = uv.reshape(-1, 2)[rim(shape)]
            cut = allowance(border, width)
            if np.ptp(cut[:, 1]) > 1470 and np.ptp(cut[:, 0]) <= 1470:
                # Define grain along the circumference before nesting.
                uv = uv @ np.array([[0., -1.], [1., 0.]])
                cut = allowance(uv.reshape(-1, 2)[rim(shape)], width)
            if np.ptp(cut[:, 1]) > 1470:
                raise ValueError('Roll width')
            yield i0, j0, chunk, uv, score, cut
            return
        except ValueError as problem:
            if max(shape) <= 2:
                raise
            # A longitudinal slit is preferred on long narrow strips.
            axis = 1 if shape[1] <= shape[0] or str(problem) == 'Roll width' else 0
            if shape[axis] == 2:
                axis = 1-axis
            k = (shape[axis]-1)//2
            if axis == 1:
                k = min(range(1, shape[1]-1), key=lambda i: (i+j0 in protected, abs(i-k)))
            if axis == 1:
                yield from recurse(chunk[:, :k+1], i0, j0)
                yield from recurse(chunk[:, k:], i0, j0+k)
            else:
                yield from recurse(chunk[:k+1], i0, j0)
                yield from recurse(chunk[k:], i0+k, j0)
    yield from recurse(np.asarray(g, dtype=float), 0, 0)
