# Block 

Structure containing data about block.

## Data

- name: [] u8   ("" if it is generated block)
- ID: u32       
    - 0      - if it is air,  
    - 1-2047 - builtinBlocks
    - 2048+  - if it is generated blocks (indicating what type of block it is and some of it properties),  
- miningProperties: MiningProperties
- blockMesh: BlockMesh

### BlockID

All packed into 64 bits

- SouceID: u16 
    - 0  - engine buildin blocks
    - 1  - generated blocks
    - 2+ - game blocks (game buildins and mod loaded)
- ID: u32
    - meaning depends on context (buildins, game, mods, etc.)
- variants: (16bits total)
    - connectedID: u6 
    - randomID: u4
    - generatedID: u6


### BlockMesh

#### VoxelMesh
Full block voxel mesh (16x16x16 grid of voxels)
#### MonoBlock
One voxel representing whole block.
#### Referenced
Storing reference to block in block cache


-rotation: u6 (Up,Down,Nnorth,South,West,East)
-mirror: u3 (XY, XZ, YZ) middle mines

## Importing 

Depend on type of block, for referenced there will be shared cache.

### VoxelMesh

### MonoBlock

### Referenced

## Block cache

### Creation of blocks

Block cache is structure holding block blocks that are meant to be reused through world or placed by player.
- A) Loaded
- B) Generated
- C) Partialy generated
- D) Splited

#### Imported

Blocks imported with all their properties and voxel mesh.
You can manualy create all variants of given block you want.

#### Generated

Blocks whitch properties are loaded with recipe how to generate that block. Block generator can generate different variants. 

#### Partialy generated

Blocks have imported properties, recipe how to generate and combine meshes. And also loads meshes witch can be combined together. Creating blends of different blocks in different shapes.

#### Splited from big mesh

Blocks resulting from spliting big mesh into multiple blocks.

### Loading/Generating

Block cache should allow lazy loading. Loading / generating block variants only when needed. when not referenced for long it should unload them.