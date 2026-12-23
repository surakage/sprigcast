#pragma once
// A picture from memory (NV12) copied into a texture on the card for an encoder, without ever holding up the engine
// (Windows). Twitch Enhanced's encoders work on the engine's own Direct3D device and take their pictures this way.
//
// FFmpeg's own copy (hwcontext_d3d11va.c d3d11va_transfer_data) keeps one staging texture and maps it with no
// DO_NOT_WAIT: when the card isn't done with the picture before, that call waits for it, inside Direct3D, whose
// multithread protection keeps every other thread out of the device until it returns. The engine's frame thread then
// stood still at whatever it asked the card next. Dew's 2 h soak with a Twitch Enhanced stream (0.7 test build 3,
// 2026-12-23): 3% of frames drawn late, ~11.6 ms in the outputs' frames, ~5.3 ms of the graphics driver's in a
// camera's upload, ~4 ms in "asking how far the card is" (one query, which never waits). Recording both canvases with
// no such stream: none late.
//
// Here a few staging textures take turns and each is tried without waiting. All busy: this thread (the writer's own)
// sleeps a millisecond with the device free, and tries again.
#include <d3d11.h>
#include <wrl/client.h>

#include <chrono>
#include <cstdint>
#include <cstring>
#include <thread>

namespace sc {

class CardUploader {
  public:
    static constexpr int RING = 4;
    enum Result { DONE, BUSY, FAILED };  // BUSY: the card didn't let go of any within the wait

    // Copies width x height of NV12 into `to`, a texture of `device` with one slice and of that size.
    Result copy(ID3D11Device *device, ID3D11Texture2D *to, const uint8_t *y, int y_stride, const uint8_t *uv,
                int uv_stride, int width, int height, double wait_s = 2.0) {
        if (!device || !to || !y || !uv || width < 2 || height < 2 || width % 2 || height % 2) return FAILED;
        if (device != device_.Get() || width != width_ || height != height_) {
            reset();
            device_ = device;
            device->GetImmediateContext(&context_);
            width_ = width;
            height_ = height;
        }
        const auto began = std::chrono::steady_clock::now();
        for (int tries = 0;; ++tries) {
            Microsoft::WRL::ComPtr<ID3D11Texture2D> &slot = staging_[next_];
            next_ = (next_ + 1) % RING;
            if (!slot && !make(slot)) return FAILED;
            D3D11_MAPPED_SUBRESOURCE m = {};
            const HRESULT hr = context_->Map(slot.Get(), 0, D3D11_MAP_WRITE, D3D11_MAP_FLAG_DO_NOT_WAIT, &m);
            if (SUCCEEDED(hr)) {
                auto *out = static_cast<uint8_t *>(m.pData);
                rows(out, m.RowPitch, y, y_stride, width, height);
                rows(out + static_cast<size_t>(m.RowPitch) * height, m.RowPitch, uv, uv_stride, width, height / 2);
                context_->Unmap(slot.Get(), 0);
                context_->CopySubresourceRegion(to, 0, 0, 0, 0, slot.Get(), 0, nullptr);
                return DONE;
            }
            if (hr != DXGI_ERROR_WAS_STILL_DRAWING) return FAILED;
            if ((tries + 1) % RING) continue;  // another one may be free
            if (tries + 1 == RING) context_->Flush();  // copies nobody has sent to the card yet never finish
            if (std::chrono::duration<double>(std::chrono::steady_clock::now() - began).count() >= wait_s) return BUSY;
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
    }

    // Lets go of the device and everything on it.
    void reset() {
        for (auto &slot : staging_) slot.Reset();
        context_.Reset();
        device_.Reset();
        width_ = height_ = next_ = 0;
    }

  private:
    bool make(Microsoft::WRL::ComPtr<ID3D11Texture2D> &slot) {
        D3D11_TEXTURE2D_DESC td = {};
        td.Width = static_cast<UINT>(width_);
        td.Height = static_cast<UINT>(height_);
        td.MipLevels = 1;
        td.ArraySize = 1;
        td.Format = DXGI_FORMAT_NV12;
        td.SampleDesc.Count = 1;
        td.Usage = D3D11_USAGE_STAGING;
        td.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
        return SUCCEEDED(device_->CreateTexture2D(&td, nullptr, &slot));
    }

    static void rows(uint8_t *out, size_t pitch, const uint8_t *in, int stride, int bytes, int count) {
        for (int row = 0; row < count; ++row)
            std::memcpy(out + static_cast<size_t>(row) * pitch, in + static_cast<ptrdiff_t>(row) * stride,
                        static_cast<size_t>(bytes));
    }

    Microsoft::WRL::ComPtr<ID3D11Device> device_;
    Microsoft::WRL::ComPtr<ID3D11DeviceContext> context_;
    Microsoft::WRL::ComPtr<ID3D11Texture2D> staging_[RING];
    int width_ = 0, height_ = 0, next_ = 0;
};

}  // namespace sc
