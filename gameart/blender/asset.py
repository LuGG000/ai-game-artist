"""How an asset is put together in the scene: a root, its LOD levels and its collision objects.

A level is recognised by the custom property `gameart_lod_level` (its index), a collision object by
`gameart_collision`, never by name (docs/lod-collision.md).
"""
LEVEL_PROPERTY = "gameart_lod_level"
COLLISION_PROPERTY = "gameart_collision"


def level_objects(root):
    """{index: object} of the children of root that carry the level property."""
    return {child[LEVEL_PROPERTY]: child for child in root.children if LEVEL_PROPERTY in child}


def asset_root(obj):
    """The root of the asset an object belongs to: the parent of a level, otherwise the object itself."""
    if LEVEL_PROPERTY in obj and obj.parent is not None:
        return obj.parent
    return obj


def unseen_parts(root):
    """The LOD levels above 0 and the collision objects below root; they are not what the asset looks like."""
    levels = [level for index, level in level_objects(root).items() if index > 0]
    return [*levels, *(child for child in root.children_recursive if child.get(COLLISION_PROPERTY))]
