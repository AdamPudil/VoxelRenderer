# Material

Material defines basic properties of voxels. It is primarly used on CPU.
Render part is sent to GPU for rendering.

## Contained data

- name: []u8
- id: u64
- render: RenderProperties,
- mining: MiningProperties,

## Importing 

.toml file
For example:
```toml
id = 1
name = "Stone"
    
[rendrer]
color = [120, 85, 55]
opacity = 1.0
metalic = 0.0
```

Default values should be 0, 0.0, false etc.