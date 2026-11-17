//! Independently compiled baseline/candidate traversal comparisons. No timing
//! here is an RTX performance measurement; the experiment remains default-off.
const std = @import("std");
const gl = @import("graphics/gl.zig");
const utils = @import("graphics/gl_utils.zig");
const World = @import("world/world.zig").World;
const lighting = @import("lighting.zig");
const rendering = @import("rendering.zig");
const c = @cImport({
    @cInclude("GL/glew.h");
});
const edge = 24;
const pixels = edge * edge * 4;

pub const Suite = struct {
    programs: [5][2]c_uint = .{.{ 0, 0 }} ** 5,

    pub fn init() !Suite {
        var self = Suite{};
        errdefer self.deinit();
        for (&self.programs, 0..) |*pair, kind| {
            const path = if (kind == 0) "src/graphics/shaders/tests/chunk_cache_probe" else if (kind < 3) "src/graphics/shaders/voxel" else "src/graphics/shaders/desktop/voxel";
            for (pair, 0..) |*program, candidate| {
                var features = lighting.featuresForMode(if (kind == 0 or kind == 2 or kind == 4) .direct else .legacy);
                features.primary_chunk_cache = candidate == 1;
                // Isolate traversal from cache population order. The normal
                // render suite separately exercises cold/warm lighting caches.
                features.face_cache = false;
                program.* = try utils.createLightingProgram(path, features, lighting.sky_extra_ray_count);
            }
        }
        return self;
    }

    pub fn deinit(self: *Suite) void {
        for (self.programs) |pair| for (pair) |program| if (program != 0) {
            gl.deleteProgram(program);
        };
    }

    pub fn check(self: *const Suite, world: *World, eyes: []const [3]f32, directions: []const [3]f32, restore: c_uint) !void {
        defer gl.useProgram(restore);
        const wc = @import("world/worldConstants.zig");
        const names = [_][*:0]const u8{ "uChunkHeaderTex", "uBlockHeaderTex", "uVoxelBlockHeaderTex", "uBitmapTex", "uPaletteTex", "uIndexTex" };
        var images: [2][pixels]u8 = undefined;
        world.bindGpuTextures();
        c.glViewport(0, 0, edge, edge);
        for (self.programs, 0..) |pair, kind| {
            for (pair) |program| {
                gl.useProgram(program);
                for (names, 0..) |name, unit| gl.uniform1i(gl.getUniformLocation(program, name), @intCast(unit));
                const origin = world.gpu_region_origin_chunk;
                gl.uniform3i(gl.getUniformLocation(program, "uRegionOriginChunk"), origin[0], origin[1], origin[2]);
                gl.uniform3i(gl.getUniformLocation(program, "uRegionSizeChunks"), wc.STREAM_CHUNKS_XZ, wc.STREAM_CHUNKS_Y, wc.STREAM_CHUNKS_XZ);
                try gl.uniform2f(gl.getUniformLocation(program, "uResolution"), edge, edge);
                var policy = @import("graphics/renderPolicy.zig").Uniforms.init(program);
                try policy.upload(rendering.terrain_settings, .{ 0, 32, 0 });
                var lights = @import("graphics/pointLights.zig").Uniforms.init(program);
                lights.upload(world.scene_lights.items, world.block_lights.items, .{ 0, 32, 0 });
            }
            for (eyes, directions) |eye, direction| {
                // Probe exact hit, normal and distance words under both picking
                // and render LOD. Production pairs compare whole RGBA images.
                const passes: usize = if (kind == 0) 16 else 1;
                for (0..passes) |pass| {
                    for (pair, 0..) |program, variant| {
                        gl.useProgram(program);
                        try gl.uniform3f(gl.getUniformLocation(program, "uCamPos"), eye[0], eye[1], eye[2]);
                        try gl.uniform3f(gl.getUniformLocation(program, "uCamDir"), direction[0], direction[1], direction[2]);
                        gl.uniform3i(gl.getUniformLocation(program, "uQuery"), @intCast(pass % 8), @intCast(pass / 8), 0);
                        c.glDrawArrays(c.GL_TRIANGLES, 0, 3);
                        c.glReadPixels(0, 0, edge, edge, c.GL_RGBA, c.GL_UNSIGNED_BYTE, &images[variant]);
                    }
                    if (!std.mem.eql(u8, &images[0], &images[1])) {
                        std.debug.print("Chunk cache parity failed: shader={d} eye={any} direction={any} word={d}\n", .{ kind, eye, direction, pass });
                        return error.ChunkCacheParityMismatch;
                    }
                }
            }
        }
        if (c.glGetError() != c.GL_NO_ERROR) return error.ChunkCacheParityGlError;
    }

    pub fn authored(self: *const Suite, a: std.mem.Allocator, restore: c_uint) !void {
        const Block = @import("world/block.zig").Block;
        const Voxel = @import("world/voxel.zig").Voxel;
        for ([_]bool{ true, false }) |incremental| {
            var world = try World.init(a);
            defer world.deinit() catch {};
            world.incremental_uploads = incremental;
            const target = Block.initMono(1, Voxel.rgb(40, 180, 70));
            var glass = Voxel.rgb(200, 230, 255);
            glass.opacity = 0;
            glass.refractive_index = Voxel.encodeIor(1.5);
            const window = Block.initMono(2, glass);
            var shiny = Voxel.rgb(255, 255, 255);
            shiny.reflectiveness = 255;
            const mirror = Block.initMono(3, shiny);
            try world.setBlock(.{ -1, 0, 0 }, &window);
            try world.setBlock(.{ -2, 0, 0 }, &mirror);
            try world.setBlock(.{ 16, 0, 0 }, &target);
            try world.setBlock(.{ -17, 0, 0 }, &target);
            var detail = try Block.initVoxel(a, 4);
            defer detail.deinit(a);
            var emitter = Voxel.rgb(255, 80, 20);
            emitter.luminescence = 255;
            detail.blockData.voxel.setPaletteEntry(1, emitter);
            detail.blockData.voxel.setVoxel(0, 0, 0, 1);
            detail.blockData.voxel.setVoxel(15, 15, 15, 1);
            try world.setBlock(.{ 0, 0, 0 }, &detail);
            // Glass at the loaded volume edge must exit to air without an
            // out-of-range header fetch. Camera is inside this mono chunk.
            try world.chunks.put(.{ .x = -16, .y = 0, .z = 0 }, @import("world/worldChunk.zig").Chunk.initMono(5, glass));
            try world.render(.{ 0, 32, 0 });
            const eyes = [_][3]f32{ .{ -8, 8, 8 }, .{ 8, 8, 8 }, .{ 0, 16, 16 }, .{ -256, 8, 8 }, .{ 256, 8, 8 }, .{ -4095, 8, 8 }, .{ 100, 0.001, 8 } };
            const directions = [_][3]f32{ .{ 1, 0, 0 }, .{ -1, 0, 0 }, .{ -1, -1, -1 }, .{ -1, 0, 0 }, .{ -1, 0, 0 }, .{ -1, 0, 0 }, .{ -1, -0.00001, 0 } };
            try self.check(&world, &eyes, &directions, restore);
        }
        std.debug.print("Chunk cache: exact hit/normal/distance words and face/direct RGBA parity, both GLSL profiles and upload modes, glass/reflections/region exits passed\n", .{});
    }
};
