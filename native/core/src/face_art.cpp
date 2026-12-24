// Drawing on faces in Direct3D 11 (face_art.h, face_draw.h).
#include "face_art.h"

#include "shader_face.h"

namespace sc {

namespace {

HRESULT make(sc_device &dev, FaceArt &art) {
    ComPtr<ID3DBlob> vs_code, ps_code;
    HRESULT hr = compile(FACE_HLSL, sizeof FACE_HLSL - 1, "vs_main", "vs_4_0", vs_code);
    if (SUCCEEDED(hr)) hr = compile(FACE_HLSL, sizeof FACE_HLSL - 1, "ps_main", "ps_4_0", ps_code);
    if (FAILED(hr)) return hr;
    hr = dev.device->CreateVertexShader(vs_code->GetBufferPointer(), vs_code->GetBufferSize(), nullptr, &art.vs);
    if (FAILED(hr)) return hr;
    hr = dev.device->CreatePixelShader(ps_code->GetBufferPointer(), ps_code->GetBufferSize(), nullptr, &art.ps);
    if (FAILED(hr)) return hr;
    const D3D11_INPUT_ELEMENT_DESC parts[] = {
        {"POSITION", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0},
        {"TEXCOORD", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 8, D3D11_INPUT_PER_VERTEX_DATA, 0},
        {"TEXCOORD", 1, DXGI_FORMAT_R32G32_FLOAT, 0, 16, D3D11_INPUT_PER_VERTEX_DATA, 0},
        {"TEXCOORD", 2, DXGI_FORMAT_R32G32_FLOAT, 0, 24, D3D11_INPUT_PER_VERTEX_DATA, 0},
    };
    static_assert(sizeof(face::Vertex) == 32, "four pairs");
    hr = dev.device->CreateInputLayout(parts, 4, vs_code->GetBufferPointer(), vs_code->GetBufferSize(), &art.layout);
    if (FAILED(hr)) return hr;
    D3D11_BUFFER_DESC cb = {};
    cb.ByteWidth = sizeof(face::Numbers);
    cb.Usage = D3D11_USAGE_DYNAMIC;
    cb.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    cb.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    hr = dev.device->CreateBuffer(&cb, nullptr, &art.constants);
    if (FAILED(hr)) return hr;
    D3D11_SAMPLER_DESC sd = {};
    sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
    sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
    sd.MaxLOD = D3D11_FLOAT32_MAX;
    return dev.device->CreateSamplerState(&sd, &art.clamp);
}

// `bytes` of `data` into a buffer the card reads, made bigger when they don't fit.
bool fill(sc_device &dev, ComPtr<ID3D11Buffer> &buffer, UINT &room, UINT kind, const void *data, size_t bytes) {
    if (!buffer || room < bytes) {
        D3D11_BUFFER_DESC d = {};
        d.ByteWidth = static_cast<UINT>(bytes + bytes / 2);
        d.Usage = D3D11_USAGE_DYNAMIC;
        d.BindFlags = kind;
        d.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
        buffer.Reset();
        room = 0;
        if (FAILED(dev.device->CreateBuffer(&d, nullptr, &buffer))) return false;
        room = d.ByteWidth;
    }
    D3D11_MAPPED_SUBRESOURCE mapped;
    if (FAILED(dev.context->Map(buffer.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &mapped))) return false;
    std::memcpy(mapped.pData, data, bytes);
    dev.context->Unmap(buffer.Get(), 0);
    return true;
}

}  // namespace

bool face_art_ready(sc_device &dev) {
    if (!dev.comp.face_art) dev.comp.face_art = std::make_shared<FaceArt>();
    FaceArt &art = *dev.comp.face_art;
    if (art.clamp || art.failed) return !art.failed;
    const HRESULT hr = make(dev, art);
    if (SUCCEEDED(hr)) return true;
    art.failed = true;
    fail_hr(SC_ERR_DEVICE, "Making the shaders for pictures on faces", hr);
    log_line(SC_LOG_ERROR, std::string("engine: pictures on faces can't be drawn here: ") + sc_last_error());
    return false;
}

void face_art_draw(sc_device &dev, const face::Shape &shape, const face::Numbers &numbers,
                   ID3D11ShaderResourceView *const (&textures)[4]) {
    if (shape.corners.empty()) return;
    FaceArt &art = *dev.comp.face_art;
    ID3D11DeviceContext *c = dev.context.Get();
    if (!fill(dev, art.vertices, art.vertices_room, D3D11_BIND_VERTEX_BUFFER, shape.vertices.data(),
              shape.vertices.size() * sizeof(face::Vertex)) ||
        !fill(dev, art.corners, art.corners_room, D3D11_BIND_INDEX_BUFFER, shape.corners.data(),
              shape.corners.size() * sizeof(uint16_t)))
        return;
    D3D11_MAPPED_SUBRESOURCE mapped;
    if (FAILED(c->Map(art.constants.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &mapped))) return;
    std::memcpy(mapped.pData, &numbers, sizeof numbers);
    c->Unmap(art.constants.Get(), 0);
    c->IASetInputLayout(art.layout.Get());
    c->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    const UINT stride = sizeof(face::Vertex), offset = 0;
    ID3D11Buffer *vertices[] = {art.vertices.Get()};
    c->IASetVertexBuffers(0, 1, vertices, &stride, &offset);
    c->IASetIndexBuffer(art.corners.Get(), DXGI_FORMAT_R16_UINT, 0);
    c->VSSetShader(art.vs.Get(), nullptr, 0);
    c->PSSetShader(art.ps.Get(), nullptr, 0);
    ID3D11Buffer *buffers[] = {art.constants.Get()};
    c->VSSetConstantBuffers(0, 1, buffers);
    c->PSSetConstantBuffers(0, 1, buffers);
    ID3D11SamplerState *samplers[] = {art.clamp.Get()};
    c->PSSetSamplers(0, 1, samplers);
    c->PSSetShaderResources(0, 4, textures);
    c->DrawIndexed(static_cast<UINT>(shape.corners.size()), 0, 0);
    ID3D11ShaderResourceView *none[4] = {nullptr, nullptr, nullptr, nullptr};
    c->PSSetShaderResources(0, 4, none);
}

void face_art_rest(sc_device &dev, double now) {
    if (!dev.comp.face_art) return;
    auto &rooms = dev.comp.face_art->rooms;
    for (auto it = rooms.begin(); it != rooms.end();)
        it = now - it->second.used > face::ROOM_KEPT_S ? rooms.erase(it) : std::next(it);
}

void warm_face_shaders() {
    ComPtr<ID3DBlob> code;
    compile(FACE_HLSL, sizeof FACE_HLSL - 1, "vs_main", "vs_4_0", code);
    compile(FACE_HLSL, sizeof FACE_HLSL - 1, "ps_main", "ps_4_0", code);
}

}  // namespace sc
