// Drawing on faces in OpenGL (gl_face_draw.h, face_draw.h).
#include "gl_face_draw.h"

#include "shader_face.h"

namespace sc::gl {

bool face_art_ready(sc_device &dev) {
    if (!dev.comp.face_art) dev.comp.face_art = std::make_shared<FaceArt>();
    FaceArt &art = *dev.comp.face_art;
    if (art.program.id || art.failed) return !art.failed;
    std::string why;
    art.program.id = program(FACE_GLSL_VERTEX, FACE_GLSL_FRAGMENT, why);
    if (!art.program.id) {
        art.failed = true;
        log_line(SC_LOG_ERROR, "engine: pictures on faces can't be drawn here: " + why);
        return false;
    }
    glUseProgram(art.program.id);
    const char *names[4] = {"paint", "camera", "person_mask", "room"};
    for (int i = 0; i < 4; ++i) glUniform1i(art.program.where(names[i]), i);
    glGenVertexArrays(1, &art.program.vao);
    glGenBuffers(1, &art.program.vbo);
    glGenBuffers(1, &art.corners);
    glBindVertexArray(art.program.vao);
    glBindBuffer(GL_ARRAY_BUFFER, art.program.vbo);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, art.corners);
    static_assert(sizeof(sc::face::Vertex) == 8 * sizeof(float), "two fours");
    for (GLuint i = 0; i < 2; ++i) {
        glVertexAttribPointer(i, 4, GL_FLOAT, GL_FALSE, sizeof(sc::face::Vertex),
                              reinterpret_cast<void *>(i * 4 * sizeof(float)));
        glEnableVertexAttribArray(i);
    }
    return true;
}

void face_art_draw(sc_device &dev, const sc::face::Shape &shape, const sc::face::Numbers &numbers,
                   const GLuint (&textures)[4]) {
    if (shape.corners.empty()) return;
    FaceArt &art = *dev.comp.face_art;
    glUseProgram(art.program.id);
    glUniform4fv(art.program.where("k"), 7, &numbers.k[0][0]);
    for (int i = 3; i >= 0; --i) {
        glActiveTexture(static_cast<GLenum>(GL_TEXTURE0 + i));
        glBindTexture(GL_TEXTURE_2D, textures[i]);
    }
    glBindVertexArray(art.program.vao);
    glBindBuffer(GL_ARRAY_BUFFER, art.program.vbo);
    // (new storage each time: the card may still be reading the last frame's)
    glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(shape.vertices.size() * sizeof(sc::face::Vertex)),
                 shape.vertices.data(), GL_STREAM_DRAW);
    glBufferData(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLsizeiptr>(shape.corners.size() * sizeof(uint16_t)),
                 shape.corners.data(), GL_STREAM_DRAW);
    glDrawElements(GL_TRIANGLES, static_cast<GLsizei>(shape.corners.size()), GL_UNSIGNED_SHORT, nullptr);
}

void face_art_rest(sc_device &dev, double now) {
    if (!dev.comp.face_art) return;
    auto &rooms = dev.comp.face_art->rooms;
    for (auto it = rooms.begin(); it != rooms.end();)
        it = now - it->second.used > sc::face::ROOM_KEPT_S ? rooms.erase(it) : std::next(it);
}

void face_art_release(sc_device &dev) {
    if (!dev.comp.face_art) return;
    FaceArt &art = *dev.comp.face_art;
    if (art.program.vao) glDeleteVertexArrays(1, &art.program.vao);
    if (art.program.vbo) glDeleteBuffers(1, &art.program.vbo);
    if (art.corners) glDeleteBuffers(1, &art.corners);
    if (art.program.id) glDeleteProgram(art.program.id);
    dev.comp.face_art.reset();
}

}  // namespace sc::gl
