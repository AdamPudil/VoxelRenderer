# MiningProperties

Contains data about how block/voxels/etc. is breakable. Should be stored separate from material. It can be reused in different parts.

## Behavior
Durability says how strong is that material.
bitField indicates some basic stuff about how is that thing breakable.
toolInteractions lists how that toolType interacts with this material for example dirt is best done with showel and drill and bit worse with pickaxe and hoe.

## Data
- durability: u16
- bitField: BitField
- toolInteractions: ToolInteraction[]

### BitField
- breakable: bool
- breakableByHand: bool
- breakableByExplosion: bool
- breakableByEntities: bool

### ToolInteraction
- toolTypeID: u16
- toolEfectivness: u8

## Importing

.toml file

For example:

```toml
ID = 0
name = "ByShovel"
durability = 256

[bitField]
    breakable = true
    breakableByHand = true
    breakableByExlosions = true

[[toolInteractions]]
    toolTypeID = 1
    toolEffectivness = 256
[[toolInteractions]]
    toolTypeID = 2
    toolEffectivness = 192

```

Default values should be 0, 0.0, false etc.