#version 420 core
#include "../include/frag_traverse.glsl"
uniform ivec3 uQuery;
out vec4 fragColor;
void main() {
    // One full 32-bit word per pixel, without modulo hit-coordinate aliases
    // or a floating-point comparison tolerance. Query x selects the word.
    vec3 direction = getRay(gl_FragCoord.xy);
    int region;
    VoxelData initial = sampleMaterial(ivec3(floor(uCamPos)), region);
    VoxelData medium = isGlass(initial) ? initial : decodeVoxel(uvec2(0u));
    ivec3 cell; vec3 normal, point; float distance; VoxelData material;
    bool hit = traceBoundary(uCamPos, direction, medium, cell, normal, point, distance, material, uQuery.y != 0);
    uint word = hit ? 1u : 0u;
    if (hit) {
        if (uQuery.x < 3) word = uint(cell[uQuery.x]);
        else if (uQuery.x < 6) word = floatBitsToUint(normal[uQuery.x - 3]);
        else if (uQuery.x == 6) word = floatBitsToUint(distance);
    }
    fragColor = vec4(uvec4(word, word >> 8u, word >> 16u, word >> 24u) & uvec4(255u)) / 255.0;
    return;
}
