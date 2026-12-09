// SprigCast's own camera reader for Windows (camera_reader.h): a DirectShow graph of the camera and a small
// sink of our own that copies each picture into one of three buffers kept for as long as the camera is open.
// Written from the DirectShow documentation without the SDK base classes (as native/camera/sprigcast_dshow.cpp,
// the other end of a camera).
#ifdef _WIN32

#include "camera_reader.h"

#include <windows.h>
#include <dshow.h>
#include <dvdmedia.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cwchar>
#include <mutex>
#include <vector>

#ifdef _MSC_VER
#  pragma comment(lib, "strmiids.lib")
#  pragma comment(lib, "oleaut32.lib")
#endif

namespace sc::cam {
namespace {

double now_s() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

std::string hr_text(HRESULT hr) {
    char text[32];
    std::snprintf(text, sizeof text, "0x%08lX", static_cast<unsigned long>(hr));
    return text;
}

// A COM pointer let go of when it goes.
template <class T>
struct Com {
    T *p = nullptr;
    Com() = default;
    Com(const Com &) = delete;
    Com &operator=(const Com &) = delete;
    ~Com() { reset(); }
    void reset() {
        if (p) p->Release();
        p = nullptr;
    }
    T **out() {
        reset();
        return &p;
    }
    void **as_void() { return reinterpret_cast<void **>(out()); }
    T *operator->() const { return p; }
    T *get() const { return p; }
    explicit operator bool() const { return p != nullptr; }
};

void free_type(AM_MEDIA_TYPE &mt) {
    if (mt.cbFormat && mt.pbFormat) CoTaskMemFree(mt.pbFormat);
    mt.cbFormat = 0;
    mt.pbFormat = nullptr;
    if (mt.pUnk) mt.pUnk->Release();
    mt.pUnk = nullptr;
}

void delete_type(AM_MEDIA_TYPE *mt) {
    if (!mt) return;
    free_type(*mt);
    CoTaskMemFree(mt);
}

HRESULT copy_type(AM_MEDIA_TYPE &to, const AM_MEDIA_TYPE &from) {
    to = from;
    to.pUnk = nullptr;
    to.pbFormat = nullptr;
    if (from.cbFormat && from.pbFormat) {
        to.pbFormat = static_cast<BYTE *>(CoTaskMemAlloc(from.cbFormat));
        if (!to.pbFormat) {
            to.cbFormat = 0;
            return E_OUTOFMEMORY;
        }
        std::memcpy(to.pbFormat, from.pbFormat, from.cbFormat);
    } else {
        to.cbFormat = 0;
    }
    return S_OK;
}

// A media type freed when it goes (the ones DirectShow hands out with CoTaskMemAlloc).
struct TypePtr {
    AM_MEDIA_TYPE *mt = nullptr;
    TypePtr() = default;
    explicit TypePtr(AM_MEDIA_TYPE *t) : mt(t) {}
    TypePtr(const TypePtr &) = delete;
    TypePtr &operator=(const TypePtr &) = delete;
    ~TypePtr() { delete_type(mt); }
    void reset(AM_MEDIA_TYPE *t = nullptr) {
        delete_type(mt);
        mt = t;
    }
    AM_MEDIA_TYPE **out() {
        reset();
        return &mt;
    }
    AM_MEDIA_TYPE *release() {
        AM_MEDIA_TYPE *t = mt;
        mt = nullptr;
        return t;
    }
};

GUID fourcc_guid(DWORD fourcc) {
    return GUID{fourcc, 0x0000, 0x0010, {0x80, 0x00, 0x00, 0xaa, 0x00, 0x38, 0x9b, 0x71}};
}

bool layout_of(const GUID &subtype, Layout &out) {
    struct Known {
        DWORD fourcc;
        Layout layout;
    };
    static const Known KNOWN[] = {
        {MAKEFOURCC('N', 'V', '1', '2'), Layout::nv12}, {MAKEFOURCC('Y', 'U', 'Y', '2'), Layout::yuy2},
        {MAKEFOURCC('Y', 'U', 'Y', 'V'), Layout::yuy2}, {MAKEFOURCC('Y', 'U', 'N', 'V'), Layout::yuy2},
        {MAKEFOURCC('U', 'Y', 'V', 'Y'), Layout::uyvy}, {MAKEFOURCC('H', 'D', 'Y', 'C'), Layout::uyvy},
        {MAKEFOURCC('I', '4', '2', '0'), Layout::i420}, {MAKEFOURCC('I', 'Y', 'U', 'V'), Layout::i420},
        {MAKEFOURCC('Y', 'V', '1', '2'), Layout::yv12},
    };
    for (const Known &k : KNOWN) {
        if (subtype == fourcc_guid(k.fourcc)) {
            out = k.layout;
            return true;
        }
    }
    if (subtype == MEDIASUBTYPE_RGB32 || subtype == MEDIASUBTYPE_ARGB32) {
        out = Layout::bgr0;
        return true;
    }
    if (subtype == MEDIASUBTYPE_RGB24) {
        out = Layout::bgr24;
        return true;
    }
    return false;
}

const char *ffmpeg_name(Layout layout) {  // as FFmpeg names it: the same log lines as before
    switch (layout) {
    case Layout::nv12: return "nv12";
    case Layout::yuy2: return "yuyv422";
    case Layout::uyvy: return "uyvy422";
    case Layout::i420:
    case Layout::yv12: return "yuv420p";
    case Layout::bgr0: return "bgr0";
    case Layout::bgr24: return "bgr24";
    }
    return "?";
}

// The formats a pixel_format option means. False: one this reader doesn't know.
bool layouts_named(const std::string &name, std::vector<Layout> &out) {
    if (name == "nv12") out = {Layout::nv12};
    else if (name == "yuyv422") out = {Layout::yuy2};
    else if (name == "uyvy422") out = {Layout::uyvy};
    else if (name == "yuv420p") out = {Layout::i420, Layout::yv12};
    else if (name == "bgr0") out = {Layout::bgr0};
    else if (name == "bgr24") out = {Layout::bgr24};
    else return false;
    return true;
}

const BITMAPINFOHEADER *header_of(const AM_MEDIA_TYPE &mt, const RECT **source = nullptr,
                                  REFERENCE_TIME *interval = nullptr, DWORD *control = nullptr) {
    if (!mt.pbFormat) return nullptr;
    if (mt.formattype == FORMAT_VideoInfo && mt.cbFormat >= sizeof(VIDEOINFOHEADER)) {
        auto *v = reinterpret_cast<const VIDEOINFOHEADER *>(mt.pbFormat);
        if (source) *source = &v->rcSource;
        if (interval) *interval = v->AvgTimePerFrame;
        if (control) *control = 0;
        return &v->bmiHeader;
    }
    if (mt.formattype == FORMAT_VideoInfo2 && mt.cbFormat >= sizeof(VIDEOINFOHEADER2)) {
        auto *v = reinterpret_cast<const VIDEOINFOHEADER2 *>(mt.pbFormat);
        if (source) *source = &v->rcSource;
        if (interval) *interval = v->AvgTimePerFrame;
        if (control) *control = v->dwControlFlags;
        return &v->bmiHeader;
    }
    return nullptr;
}

BITMAPINFOHEADER *edit_header(AM_MEDIA_TYPE &mt, RECT **source, RECT **target, REFERENCE_TIME **interval) {
    if (!mt.pbFormat) return nullptr;
    if (mt.formattype == FORMAT_VideoInfo && mt.cbFormat >= sizeof(VIDEOINFOHEADER)) {
        auto *v = reinterpret_cast<VIDEOINFOHEADER *>(mt.pbFormat);
        *source = &v->rcSource;
        *target = &v->rcTarget;
        *interval = &v->AvgTimePerFrame;
        return &v->bmiHeader;
    }
    if (mt.formattype == FORMAT_VideoInfo2 && mt.cbFormat >= sizeof(VIDEOINFOHEADER2)) {
        auto *v = reinterpret_cast<VIDEOINFOHEADER2 *>(mt.pbFormat);
        *source = &v->rcSource;
        *target = &v->rcTarget;
        *interval = &v->AvgTimePerFrame;
        return &v->bmiHeader;
    }
    return nullptr;
}

// Bytes in a row of the first plane for a picture biWidth wide (DirectShow's own rules: RGB rows to 4 bytes).
int stride_of(Layout layout, LONG bi_width) {
    switch (layout) {
    case Layout::nv12:
    case Layout::i420:
    case Layout::yv12: return static_cast<int>(bi_width);
    case Layout::yuy2:
    case Layout::uyvy: return static_cast<int>(bi_width) * 2;
    case Layout::bgr0: return static_cast<int>(bi_width) * 4;
    case Layout::bgr24: return (static_cast<int>(bi_width) * 3 + 3) & ~3;
    }
    return 0;
}

size_t bytes_of(const Frame &shape) {
    const size_t rows = static_cast<size_t>(shape.height);
    const size_t plane = static_cast<size_t>(shape.stride) * rows;
    const bool planar = shape.layout == Layout::nv12 || shape.layout == Layout::i420 || shape.layout == Layout::yv12;
    return planar ? plane + plane / 2 : plane;
}

// The picture layout a raw video type gives. False: not raw, or not a video type this reader takes.
bool shape_of(const AM_MEDIA_TYPE &mt, Frame &out) {
    if (mt.majortype != MEDIATYPE_Video) return false;
    const RECT *source = nullptr;
    const BITMAPINFOHEADER *bih = header_of(mt, &source);
    if (!bih || !layout_of(mt.subtype, out.layout)) return false;
    const LONG height = bih->biHeight < 0 ? -bih->biHeight : bih->biHeight;
    if (bih->biWidth <= 0 || height <= 0 || bih->biWidth > 16384 || height > 16384) return false;
    out.width = static_cast<int>(bih->biWidth);
    out.height = static_cast<int>(height);
    if (source && source->right > source->left && source->bottom > source->top && source->left == 0 &&
        source->top == 0 && source->right <= bih->biWidth && source->bottom <= height) {
        out.width = static_cast<int>(source->right);  // a row padded past the picture: only the picture is shown
        out.height = static_cast<int>(source->bottom);
    }
    out.stride = stride_of(out.layout, bih->biWidth);
    out.bottom_up = (out.layout == Layout::bgr0 || out.layout == Layout::bgr24) && bih->biHeight > 0;
    out.data = nullptr;
    out.size = 0;
    return true;
}

// DirectShow's extended color format (VIDEOINFOHEADER2's dwControlFlags, DXVA_ExtendedFormat's bits).
Colors colors_of(const AM_MEDIA_TYPE &mt) {
    Colors c;
    DWORD flags = 0;
    if (!header_of(mt, nullptr, nullptr, &flags) || !(flags & AMCONTROL_COLORINFO_PRESENT)) return c;
    const unsigned range = (flags >> 12) & 0x7, matrix = (flags >> 15) & 0x7, transfer = (flags >> 27) & 0x1f;
    c.range = range == 1 ? 1 : range == 2 ? 2 : 0;
    c.matrix = matrix == 1 ? 709 : (matrix == 2 || matrix == 3) ? 601 : (matrix == 4 || matrix == 5) ? 2020 : 0;
    c.transfer = transfer == 0 ? 0 : transfer == 15 ? 2 : transfer == 16 ? 3 : 1;
    return c;
}

// ---- what a mode asks ------------------------------------------------------------------------------------------

struct Want {
    bool empty = true;                // no options: the camera's current mode
    int width = 0, height = 0;        // 0: any
    int64_t interval = 0;             // 100 ns units, as DirectShow counts (0: any)
    double fps = 0;
    std::vector<Layout> formats;      // empty: any raw one
};

bool parse_rate(const std::string &text, int64_t &interval, double &fps) {
    char *end = nullptr;
    const size_t slash = text.find('/');
    if (slash != std::string::npos) {
        const long long num = std::strtoll(text.c_str(), &end, 10);
        const long long den = std::strtoll(text.c_str() + slash + 1, nullptr, 10);
        if (num <= 0 || den <= 0) return false;
        interval = den * 10000000LL / num;  // as FFmpeg's dshow input works it out
        fps = static_cast<double>(num) / static_cast<double>(den);
    } else {
        const double value = std::strtod(text.c_str(), &end);
        if (!(value > 0) || value > 1000) return false;
        interval = static_cast<int64_t>(10000000.0 / value);
        fps = value;
    }
    return interval > 0;
}

// False when the options ask something this reader doesn't do (a codec, an option it doesn't know).
bool parse_options(const std::string &options, Want &want, std::string &why) {
    want = Want{};
    size_t at = 0;
    while (at < options.size()) {
        size_t end = options.find(':', at);
        if (end == std::string::npos) end = options.size();
        const std::string item = options.substr(at, end - at);
        at = end + 1;
        if (item.empty()) continue;
        const size_t eq = item.find('=');
        const std::string key = item.substr(0, eq), value = eq == std::string::npos ? "" : item.substr(eq + 1);
        if (key == "rtbufsize") continue;  // FFmpeg's own queue: this reader keeps three pictures, always the newest
        want.empty = false;
        if (key == "video_size") {
            char *x = nullptr;
            const long w = std::strtol(value.c_str(), &x, 10);
            const long h = x && *x == 'x' ? std::strtol(x + 1, nullptr, 10) : 0;
            if (w <= 0 || h <= 0 || w > 16384 || h > 16384) {
                why = "a size it can't read: " + value;
                return false;
            }
            want.width = static_cast<int>(w);
            want.height = static_cast<int>(h);
        } else if (key == "framerate") {
            if (!parse_rate(value, want.interval, want.fps)) {
                why = "a rate it can't read: " + value;
                return false;
            }
        } else if (key == "pixel_format") {
            if (!layouts_named(value, want.formats)) {
                why = "a format it doesn't take: " + value;
                return false;
            }
        } else {  // vcodec (MJPEG, H.264) and anything else: FFmpeg's
            why = key + "=" + value + " is FFmpeg's";
            return false;
        }
    }
    return true;
}

bool device_name(const std::string &name, std::wstring &out) {
    if (name.rfind("video=", 0) != 0 || name.size() <= 6) return false;
    const std::string utf8 = name.substr(6);
    const int n = MultiByteToWideChar(CP_UTF8, 0, utf8.c_str(), static_cast<int>(utf8.size()), nullptr, 0);
    if (n <= 0) return false;
    out.assign(static_cast<size_t>(n), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, utf8.c_str(), static_cast<int>(utf8.size()), out.data(), n);
    return true;
}

// ---- the sink: our end of the graph ----------------------------------------------------------------------------

// What the sink and the reader share. The sink writes on DirectShow's streaming thread; the reader takes on the
// camera player's.
struct Shared {
    std::mutex lock;
    std::condition_variable came;
    struct Slot {
        std::vector<uint8_t> bytes;  // made once at the picture's size, reused from then on
        Frame shape;
    };
    Slot slots[3];
    int newest = -1, taken = -1;
    Frame shape;  // the connected type's layout (data null)
    double gap = 0, last = -1e9;
    Tally tally;
};

class Sink;

class SinkPin final : public IPin, public IMemInputPin {
public:
    SinkPin(Sink *filter, std::shared_ptr<Shared> shared) : filter_(filter), shared_(std::move(shared)) {}
    ~SinkPin() {
        if (connected_) connected_->Release();
        free_type(type_);
    }
    void want(const AM_MEDIA_TYPE &mt) {
        want_subtype_ = mt.subtype;
        Frame shape;
        if (shape_of(mt, shape)) {
            want_w_ = shape.width;
            want_h_ = shape.height;
        }
    }

    // IUnknown (the filter counts for both)
    STDMETHODIMP QueryInterface(REFIID riid, void **ppv) override;
    STDMETHODIMP_(ULONG) AddRef() override;
    STDMETHODIMP_(ULONG) Release() override;

    // IPin
    STDMETHODIMP Connect(IPin *, const AM_MEDIA_TYPE *) override { return E_UNEXPECTED; }  // an input pin
    STDMETHODIMP ReceiveConnection(IPin *from, const AM_MEDIA_TYPE *mt) override {
        if (!from || !mt) return E_POINTER;
        std::lock_guard<std::mutex> hold(pin_lock_);
        if (connected_) return VFW_E_ALREADY_CONNECTED;
        if (!accepts(*mt)) return VFW_E_TYPE_NOT_ACCEPTED;
        free_type(type_);
        if (FAILED(copy_type(type_, *mt))) return E_OUTOFMEMORY;
        Frame shape;
        shape_of(*mt, shape);
        {
            std::lock_guard<std::mutex> hold_shared(shared_->lock);
            shared_->shape = shape;
        }
        connected_ = from;
        connected_->AddRef();
        return S_OK;
    }
    STDMETHODIMP Disconnect() override {
        std::lock_guard<std::mutex> hold(pin_lock_);
        if (!connected_) return S_FALSE;
        connected_->Release();
        connected_ = nullptr;
        free_type(type_);
        return S_OK;
    }
    STDMETHODIMP ConnectedTo(IPin **pin) override {
        if (!pin) return E_POINTER;
        std::lock_guard<std::mutex> hold(pin_lock_);
        *pin = connected_;
        if (!connected_) return VFW_E_NOT_CONNECTED;
        connected_->AddRef();
        return S_OK;
    }
    STDMETHODIMP ConnectionMediaType(AM_MEDIA_TYPE *mt) override {
        if (!mt) return E_POINTER;
        std::lock_guard<std::mutex> hold(pin_lock_);
        std::memset(mt, 0, sizeof *mt);
        if (!connected_) return VFW_E_NOT_CONNECTED;
        return copy_type(*mt, type_);
    }
    STDMETHODIMP QueryPinInfo(PIN_INFO *info) override;
    STDMETHODIMP QueryDirection(PIN_DIRECTION *dir) override {
        if (!dir) return E_POINTER;
        *dir = PINDIR_INPUT;
        return S_OK;
    }
    STDMETHODIMP QueryId(LPWSTR *id) override {
        if (!id) return E_POINTER;
        *id = static_cast<LPWSTR>(CoTaskMemAlloc(sizeof(L"In")));
        if (!*id) return E_OUTOFMEMORY;
        std::memcpy(*id, L"In", sizeof(L"In"));
        return S_OK;
    }
    STDMETHODIMP QueryAccept(const AM_MEDIA_TYPE *mt) override { return mt && accepts(*mt) ? S_OK : S_FALSE; }
    STDMETHODIMP EnumMediaTypes(IEnumMediaTypes **out) override;
    STDMETHODIMP QueryInternalConnections(IPin **, ULONG *) override { return E_NOTIMPL; }
    STDMETHODIMP EndOfStream() override { return S_OK; }
    STDMETHODIMP BeginFlush() override { return S_OK; }
    STDMETHODIMP EndFlush() override { return S_OK; }
    STDMETHODIMP NewSegment(REFERENCE_TIME, REFERENCE_TIME, double) override { return S_OK; }

    // IMemInputPin: the camera's own buffers (its allocator); we only read them.
    STDMETHODIMP GetAllocator(IMemAllocator **out) override {
        if (out) *out = nullptr;
        return VFW_E_NO_ALLOCATOR;
    }
    STDMETHODIMP NotifyAllocator(IMemAllocator *, BOOL) override { return S_OK; }
    STDMETHODIMP GetAllocatorRequirements(ALLOCATOR_PROPERTIES *) override { return E_NOTIMPL; }
    STDMETHODIMP Receive(IMediaSample *sample) override {
        if (!sample) return E_POINTER;
        try {
            take(sample);
        } catch (...) {  // nothing ever crosses back into DirectShow's thread; the picture is left out
        }
        return S_OK;
    }
    STDMETHODIMP ReceiveMultiple(IMediaSample **samples, long count, long *done) override {
        if (done) *done = 0;
        if (!samples) return E_POINTER;
        for (long i = 0; i < count; ++i) {
            Receive(samples[i]);
            if (done) *done = i + 1;
        }
        return S_OK;
    }
    STDMETHODIMP ReceiveCanBlock() override { return S_FALSE; }

private:
    bool accepts(const AM_MEDIA_TYPE &mt) const {
        Frame shape;
        if (!shape_of(mt, shape)) return false;
        if (want_w_ && (mt.subtype != want_subtype_ || shape.width != want_w_ || shape.height != want_h_)) return false;
        return true;
    }

    // One picture from the camera: skipped when it comes faster than wanted, else copied into a free buffer.
    void take(IMediaSample *sample) {
        AM_MEDIA_TYPE *changed = nullptr;  // a camera may change its format between pictures
        if (sample->GetMediaType(&changed) == S_OK && changed) {
            Frame shape;
            const bool ok = shape_of(*changed, shape);
            delete_type(changed);
            std::lock_guard<std::mutex> hold(shared_->lock);
            if (ok) shared_->shape = shape;
        }
        BYTE *from = nullptr;
        if (FAILED(sample->GetPointer(&from)) || !from) return;
        const long length = sample->GetActualDataLength();
        const double now = now_s();
        Shared &s = *shared_;
        int slot = -1;
        Frame shape;
        {
            std::lock_guard<std::mutex> hold(s.lock);
            ++s.tally.arrived;
            if (s.gap > 0 && now - s.last < s.gap) {  // a camera faster than wanted: left before any copy
                ++s.tally.skipped;
                return;
            }
            shape = s.shape;
            if (!shape.width || length <= 0 || static_cast<size_t>(length) < bytes_of(shape)) {
                ++s.tally.short_;
                return;
            }
            // On a steady beat, not from this arrival: a late picture doesn't push the next one out of its slot.
            const double step = s.gap / 0.95;
            s.last = (s.gap > 0 && now - s.last < 2 * step) ? s.last + step : now;
            for (int i = 0; i < 3; ++i) {  // three buffers: the one being read, the newest, and this one
                if (i != s.newest && i != s.taken) {
                    slot = i;
                    break;
                }
            }
        }
        if (slot < 0) return;
        // Only this thread writes, and the reader never touches a buffer that is neither newest nor taken: the
        // copy needs no lock. The buffer grows once, to the picture's size; after that it's the same memory.
        Shared::Slot &into = s.slots[slot];
        const size_t n = bytes_of(shape);
        if (into.bytes.size() < n) into.bytes.resize(n);
        std::memcpy(into.bytes.data(), from, n);
        shape.size = n;
        into.shape = shape;
        {
            std::lock_guard<std::mutex> hold(s.lock);
            ++s.tally.copied;
            if (s.newest >= 0) ++s.tally.replaced;
            s.newest = slot;
        }
        s.came.notify_one();
    }

    Sink *filter_;
    std::shared_ptr<Shared> shared_;
    std::mutex pin_lock_;
    IPin *connected_ = nullptr;
    AM_MEDIA_TYPE type_ = {};
    GUID want_subtype_ = GUID_NULL;
    int want_w_ = 0, want_h_ = 0;
};

// {7A3C1C52-6F0D-4E5B-9F37-2B1D8E5A4C61}: only so the graph can ask; never registered.
const CLSID CLSID_SprigCastReader = {0x7a3c1c52, 0x6f0d, 0x4e5b, {0x9f, 0x37, 0x2b, 0x1d, 0x8e, 0x5a, 0x4c, 0x61}};

class Sink final : public IBaseFilter {
public:
    explicit Sink(std::shared_ptr<Shared> shared) : pin_(this, std::move(shared)) {}
    SinkPin *pin() { return &pin_; }

    STDMETHODIMP QueryInterface(REFIID riid, void **ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == IID_IPersist || riid == IID_IMediaFilter || riid == IID_IBaseFilter) {
            *ppv = static_cast<IBaseFilter *>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return static_cast<ULONG>(++refs_); }
    STDMETHODIMP_(ULONG) Release() override {
        const long left = --refs_;
        if (left == 0) delete this;
        return static_cast<ULONG>(left);
    }

    // IPersist
    STDMETHODIMP GetClassID(CLSID *id) override {
        if (!id) return E_POINTER;
        *id = CLSID_SprigCastReader;
        return S_OK;
    }
    // IMediaFilter: a sink that takes each picture as it comes, never on a clock.
    STDMETHODIMP Stop() override {
        state_ = State_Stopped;
        return S_OK;
    }
    STDMETHODIMP Pause() override {
        state_ = State_Paused;
        return S_OK;
    }
    STDMETHODIMP Run(REFERENCE_TIME) override {
        state_ = State_Running;
        return S_OK;
    }
    STDMETHODIMP GetState(DWORD, FILTER_STATE *state) override {
        if (!state) return E_POINTER;
        *state = state_.load();
        return S_OK;
    }
    STDMETHODIMP SetSyncSource(IReferenceClock *clock) override {
        std::lock_guard<std::mutex> hold(lock_);
        if (clock) clock->AddRef();
        if (clock_) clock_->Release();
        clock_ = clock;
        return S_OK;
    }
    STDMETHODIMP GetSyncSource(IReferenceClock **clock) override {
        if (!clock) return E_POINTER;
        std::lock_guard<std::mutex> hold(lock_);
        *clock = clock_;
        if (clock_) clock_->AddRef();
        return S_OK;
    }
    // IBaseFilter
    STDMETHODIMP EnumPins(IEnumPins **out) override;
    STDMETHODIMP FindPin(LPCWSTR id, IPin **out) override {
        if (!id || !out) return E_POINTER;
        if (std::wcscmp(id, L"In") != 0) {
            *out = nullptr;
            return VFW_E_NOT_FOUND;
        }
        *out = &pin_;
        pin_.AddRef();
        return S_OK;
    }
    STDMETHODIMP QueryFilterInfo(FILTER_INFO *info) override {
        if (!info) return E_POINTER;
        std::lock_guard<std::mutex> hold(lock_);
        std::memset(info, 0, sizeof *info);
        wcsncpy_s(info->achName, name_.c_str(), _TRUNCATE);
        info->pGraph = graph_;
        if (graph_) graph_->AddRef();
        return S_OK;
    }
    STDMETHODIMP JoinFilterGraph(IFilterGraph *graph, LPCWSTR name) override {
        std::lock_guard<std::mutex> hold(lock_);
        graph_ = graph;  // not counted: the graph holds us, not the other way round
        name_ = name ? name : L"";
        return S_OK;
    }
    STDMETHODIMP QueryVendorInfo(LPWSTR *) override { return E_NOTIMPL; }

private:
    ~Sink() {
        if (clock_) clock_->Release();
    }
    std::atomic<long> refs_{1};
    std::atomic<FILTER_STATE> state_{State_Stopped};
    std::mutex lock_;
    IReferenceClock *clock_ = nullptr;
    IFilterGraph *graph_ = nullptr;
    std::wstring name_;
    SinkPin pin_;
};

STDMETHODIMP SinkPin::QueryInterface(REFIID riid, void **ppv) {
    if (!ppv) return E_POINTER;
    if (riid == IID_IUnknown || riid == IID_IPin) {
        *ppv = static_cast<IPin *>(this);
    } else if (riid == IID_IMemInputPin) {
        *ppv = static_cast<IMemInputPin *>(this);
    } else {
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    AddRef();
    return S_OK;
}
STDMETHODIMP_(ULONG) SinkPin::AddRef() { return filter_->AddRef(); }
STDMETHODIMP_(ULONG) SinkPin::Release() { return filter_->Release(); }

STDMETHODIMP SinkPin::QueryPinInfo(PIN_INFO *info) {
    if (!info) return E_POINTER;
    std::memset(info, 0, sizeof *info);
    info->pFilter = filter_;
    filter_->AddRef();
    info->dir = PINDIR_INPUT;
    wcsncpy_s(info->achName, L"In", _TRUNCATE);
    return S_OK;
}

// Our one pin, for whoever lists the sink's pins (the graph does, to put its filters in order).
class OnePin final : public IEnumPins {
public:
    OnePin(Sink *filter, bool done) : filter_(filter), done_(done) { filter_->AddRef(); }
    STDMETHODIMP QueryInterface(REFIID riid, void **ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == IID_IEnumPins) {
            *ppv = static_cast<IEnumPins *>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return static_cast<ULONG>(++refs_); }
    STDMETHODIMP_(ULONG) Release() override {
        const long left = --refs_;
        if (left == 0) delete this;
        return static_cast<ULONG>(left);
    }
    STDMETHODIMP Next(ULONG count, IPin **pins, ULONG *got) override {
        if (got) *got = 0;
        if (!pins) return E_POINTER;
        if (count == 0) return S_OK;
        if (done_) return S_FALSE;
        done_ = true;
        pins[0] = filter_->pin();
        pins[0]->AddRef();
        if (got) *got = 1;
        return count == 1 ? S_OK : S_FALSE;
    }
    STDMETHODIMP Skip(ULONG count) override {
        if (count == 0) return S_OK;
        const bool was = done_;
        done_ = true;
        return was || count > 1 ? S_FALSE : S_OK;
    }
    STDMETHODIMP Reset() override {
        done_ = false;
        return S_OK;
    }
    STDMETHODIMP Clone(IEnumPins **out) override {
        if (!out) return E_POINTER;
        *out = new (std::nothrow) OnePin(filter_, done_);
        return *out ? S_OK : E_OUTOFMEMORY;
    }

private:
    ~OnePin() { filter_->Release(); }
    std::atomic<long> refs_{1};
    Sink *filter_;
    bool done_;
};

STDMETHODIMP Sink::EnumPins(IEnumPins **out) {
    if (!out) return E_POINTER;
    *out = new (std::nothrow) OnePin(this, false);
    return *out ? S_OK : E_OUTOFMEMORY;
}

// The sink suggests no types of its own: the camera's pin offers, and we accept or not.
class NoTypes final : public IEnumMediaTypes {
public:
    STDMETHODIMP QueryInterface(REFIID riid, void **ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == IID_IEnumMediaTypes) {
            *ppv = static_cast<IEnumMediaTypes *>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return static_cast<ULONG>(++refs_); }
    STDMETHODIMP_(ULONG) Release() override {
        const long left = --refs_;
        if (left == 0) delete this;
        return static_cast<ULONG>(left);
    }
    STDMETHODIMP Next(ULONG count, AM_MEDIA_TYPE **, ULONG *got) override {
        if (got) *got = 0;
        return count == 0 ? S_OK : S_FALSE;
    }
    STDMETHODIMP Skip(ULONG count) override { return count == 0 ? S_OK : S_FALSE; }
    STDMETHODIMP Reset() override { return S_OK; }
    STDMETHODIMP Clone(IEnumMediaTypes **out) override {
        if (!out) return E_POINTER;
        *out = new (std::nothrow) NoTypes();
        return *out ? S_OK : E_OUTOFMEMORY;
    }

private:
    ~NoTypes() = default;
    std::atomic<long> refs_{1};
};

STDMETHODIMP SinkPin::EnumMediaTypes(IEnumMediaTypes **out) {
    if (!out) return E_POINTER;
    *out = new (std::nothrow) NoTypes();
    return *out ? S_OK : E_OUTOFMEMORY;
}

// ---- finding the camera ----------------------------------------------------------------------------------------

// The camera FFmpeg's dshow input would open for this name: its device path ("@device_pnp_\\?\usb#...", the
// moniker's display name with ':' as '_') or its name as Windows lists it (the first of that name).
HRESULT find_camera(const std::wstring &wanted, IBaseFilter **out) {
    *out = nullptr;
    Com<ICreateDevEnum> devices;
    HRESULT hr = CoCreateInstance(CLSID_SystemDeviceEnum, nullptr, CLSCTX_INPROC_SERVER, IID_ICreateDevEnum,
                                  devices.as_void());
    if (FAILED(hr)) return hr;
    Com<IEnumMoniker> list;
    hr = devices->CreateClassEnumerator(CLSID_VideoInputDeviceCategory, list.out(), 0);
    if (hr != S_OK || !list) return VFW_E_NOT_FOUND;  // S_FALSE: no cameras at all
    Com<IBindCtx> bind;
    CreateBindCtx(0, bind.out());
    IMoniker *each = nullptr;
    while (list->Next(1, &each, nullptr) == S_OK) {
        Com<IMoniker> moniker;
        moniker.p = each;
        bool match = false;
        LPOLESTR display = nullptr;
        if (SUCCEEDED(moniker->GetDisplayName(bind.get(), nullptr, &display)) && display) {
            std::wstring unique(display);
            CoTaskMemFree(display);
            std::replace(unique.begin(), unique.end(), L':', L'_');
            match = _wcsicmp(unique.c_str(), wanted.c_str()) == 0;
        }
        if (!match) {
            Com<IPropertyBag> bag;
            if (SUCCEEDED(moniker->BindToStorage(nullptr, nullptr, IID_IPropertyBag, bag.as_void()))) {
                VARIANT name;
                VariantInit(&name);
                if (SUCCEEDED(bag->Read(L"FriendlyName", &name, nullptr)) && name.vt == VT_BSTR && name.bstrVal)
                    match = std::wcscmp(name.bstrVal, wanted.c_str()) == 0;
                VariantClear(&name);
            }
        }
        if (match) return moniker->BindToObject(nullptr, nullptr, IID_IBaseFilter, reinterpret_cast<void **>(out));
    }
    return VFW_E_NOT_FOUND;
}

// The camera's capture pin (the one its category says), else its first output pin.
HRESULT capture_pin(IBaseFilter *filter, IPin **out) {
    *out = nullptr;
    Com<IEnumPins> pins;
    HRESULT hr = filter->EnumPins(pins.out());
    if (FAILED(hr)) return hr;
    IPin *each = nullptr;
    IPin *first = nullptr;
    while (pins->Next(1, &each, nullptr) == S_OK) {
        Com<IPin> pin;
        pin.p = each;
        PIN_DIRECTION dir;
        if (FAILED(pin->QueryDirection(&dir)) || dir != PINDIR_OUTPUT) continue;
        Com<IKsPropertySet> ks;
        if (SUCCEEDED(pin->QueryInterface(IID_IKsPropertySet, ks.as_void()))) {
            GUID category = GUID_NULL;
            DWORD got = 0;
            if (SUCCEEDED(ks->Get(AMPROPSETID_Pin, AMPROPERTY_PIN_CATEGORY, nullptr, 0, &category, sizeof category,
                                  &got)) &&
                category == PIN_CATEGORY_CAPTURE) {
                if (first) first->Release();
                *out = pin.p;
                pin.p = nullptr;
                return S_OK;
            }
        }
        if (!first) {
            first = pin.p;
            pin.p = nullptr;
        }
    }
    *out = first;
    return first ? S_OK : VFW_E_NOT_FOUND;
}

// ---- the reader ------------------------------------------------------------------------------------------------

class DShowReader final : public Reader {
public:
    DShowReader() {
        const HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        com_ = SUCCEEDED(hr);  // RPC_E_CHANGED_MODE: this thread already has COM (single-threaded): it works there
        shared_ = std::make_shared<Shared>();
    }
    ~DShowReader() override {
        if (control_) control_->Stop();  // DirectShow's thread has stopped delivering when this returns
        if (graph_) {
            if (sink_) graph_->RemoveFilter(sink_);  // (pins are let go of: nothing holds the other end)
            if (camera_) graph_->RemoveFilter(camera_.get());
        }
        events_.reset();
        control_.reset();
        pin_.reset();
        graph_.reset();
        camera_.reset();
        if (sink_) sink_->Release();
        sink_ = nullptr;
        if (com_) CoUninitialize();
    }

    bool next(Frame &out, double timeout_s) override {
        watch_events();
        Shared &s = *shared_;
        std::unique_lock<std::mutex> hold(s.lock);
        s.taken = -1;  // the last one handed out may be written again from now on
        if (!lost_.empty()) return false;
        s.came.wait_for(hold, std::chrono::duration<double>(timeout_s), [&] { return s.newest >= 0; });
        if (s.newest < 0) return false;
        s.taken = s.newest;
        s.newest = -1;
        ++s.tally.taken;
        const Shared::Slot &slot = s.slots[s.taken];
        out = slot.shape;
        out.data = slot.bytes.data();
        return true;
    }
    std::string lost() override { return lost_; }
    Tally tally() override {
        std::lock_guard<std::mutex> hold(shared_->lock);
        return shared_->tally;
    }

    // The steps of opening, in order; each says how it went.
    Outcome open(const std::string &name, const std::string &options, double gap, std::string &why) {
        Want want;
        if (!parse_options(options, want, why)) return Outcome::not_raw;
        std::wstring wanted;
        if (!device_name(name, wanted)) {
            why = "not a camera's name";
            return Outcome::not_raw;
        }
        HRESULT hr = find_camera(wanted, camera_.out());
        if (hr == VFW_E_NOT_FOUND) {
            why = "not found";
            return Outcome::refused;
        }
        if (FAILED(hr)) {
            why = "it couldn't be made (" + hr_text(hr) + ")";
            return Outcome::refused;
        }
        hr = capture_pin(camera_.get(), pin_.out());
        if (FAILED(hr)) {
            why = "it has no picture out (" + hr_text(hr) + ")";
            return Outcome::refused;
        }
        TypePtr chosen;
        Outcome outcome = choose(want, chosen, why);
        if (outcome != Outcome::opened) return outcome;

        hr = CoCreateInstance(CLSID_FilterGraph, nullptr, CLSCTX_INPROC_SERVER, IID_IGraphBuilder, graph_.as_void());
        if (FAILED(hr)) {
            why = "no DirectShow graph (" + hr_text(hr) + ")";
            return Outcome::broken;
        }
        hr = graph_->AddFilter(camera_.get(), L"Camera");
        if (FAILED(hr)) {
            why = "the camera couldn't be added (" + hr_text(hr) + ")";
            return Outcome::refused;
        }
        sink_ = new (std::nothrow) Sink(shared_);
        if (!sink_) {
            why = "out of memory";
            return Outcome::broken;
        }
        sink_->pin()->want(*chosen.mt);
        {
            // Skipping is only for a camera that really runs faster than wanted (a Facecam at 120 fps for 60). One
            // at the wanted rate arrives with jitter: the Elgato Virtual Camera at 59.9999 fps for a 60 fps canvas
            // had about 1100 of its 3600 pictures a minute left as "faster than wanted" by their arrival times
            // alone (user's PC, build 36).
            int64_t interval = 0;
            double camera_fps = 0;
            if (header_of(*chosen.mt, nullptr, &interval) && interval > 0) camera_fps = 10000000.0 / interval;
            const double wanted_fps = gap > 0 ? 0.95 / gap : 0;
            std::lock_guard<std::mutex> hold(shared_->lock);
            shared_->gap = (wanted_fps > 0 && camera_fps > wanted_fps * 1.1) ? gap : 0;
        }
        hr = graph_->AddFilter(sink_, L"SprigCast reader");
        if (FAILED(hr)) {
            why = "the reader couldn't be added (" + hr_text(hr) + ")";
            return Outcome::broken;
        }
        hr = graph_->ConnectDirect(pin_.get(), sink_->pin(), chosen.mt);
        if (FAILED(hr)) {
            why = "it wouldn't connect in that mode (" + hr_text(hr) + ")";
            return Outcome::refused;
        }
        AM_MEDIA_TYPE connected = {};  // what it really connected with (the camera may fill in the rest)
        if (SUCCEEDED(sink_->pin()->ConnectionMediaType(&connected))) {
            describe(connected);
            free_type(connected);
        } else {
            describe(*chosen.mt);
        }
        hr = graph_->QueryInterface(IID_IMediaControl, control_.as_void());
        if (SUCCEEDED(hr)) hr = graph_->QueryInterface(IID_IMediaEvent, events_.as_void());
        if (FAILED(hr)) {
            why = "the graph can't be run (" + hr_text(hr) + ")";
            return Outcome::broken;
        }
        hr = control_->Run();
        if (FAILED(hr)) {
            why = "it wouldn't start, in use by another app? (" + hr_text(hr) + ")";
            return Outcome::busy;
        }
        if (hr == S_FALSE) {  // still starting: give it a moment (a capture card can take a second)
            OAFilterState state = State_Stopped;
            control_->GetState(3000, &state);
        }
        return Outcome::opened;
    }

private:
    // The camera's mode for what's asked, set on its pin (FFmpeg's dshow input's rules: the size and rate within
    // a mode's ranges, the format named; with no format named, the first raw one).
    Outcome choose(const Want &want, TypePtr &chosen, std::string &why) {
        Com<IAMStreamConfig> config;
        pin_->QueryInterface(IID_IAMStreamConfig, config.as_void());
        if (want.empty) {  // its own mode, as it is set now
            if (!config || FAILED(config->GetFormat(chosen.out())) || !chosen.mt) {
                why = "it doesn't say its mode";
                return Outcome::refused;
            }
            Frame shape;
            if (!shape_of(*chosen.mt, shape)) {
                why = "its own mode isn't raw pictures";
                return Outcome::not_raw;
            }
            return Outcome::opened;
        }
        if (!config) {
            why = "it has no modes to choose from";
            return Outcome::refused;
        }
        int count = 0, size = 0;
        HRESULT hr = config->GetNumberOfCapabilities(&count, &size);
        if (FAILED(hr) || count <= 0 || size < static_cast<int>(sizeof(VIDEO_STREAM_CONFIG_CAPS))) {
            why = "it lists no modes (" + hr_text(hr) + ")";
            return Outcome::refused;
        }
        std::vector<BYTE> caps_bytes(static_cast<size_t>(size));
        bool compressed = false;  // a mode matched but wasn't raw (FFmpeg's to read)
        std::string refused;
        // Pass 0: a mode that lists the rate asked. Pass 1: a mode listed only faster than asked, asked to go slower
        // anyway; many UVC drivers honour a slower frame time (the Facecam MK.2 lists 1080p raw only at 120 and ran
        // at 120 for a 60 canvas, every other picture read to be skipped: ~14.5% of a core, Dew 2026-12-09).
        for (int pass = 0; pass < (want.interval ? 2 : 1); ++pass)
        for (int i = 0; i < count; ++i) {
            TypePtr mt;
            if (FAILED(config->GetStreamCaps(i, mt.out(), caps_bytes.data())) || !mt.mt) continue;
            const auto *caps = reinterpret_cast<const VIDEO_STREAM_CONFIG_CAPS *>(caps_bytes.data());
            if (mt.mt->majortype != MEDIATYPE_Video) continue;
            RECT *source = nullptr, *target = nullptr;
            REFERENCE_TIME *interval = nullptr;
            BITMAPINFOHEADER *bih = edit_header(*mt.mt, &source, &target, &interval);
            if (!bih) continue;
            const LONG bi_height = bih->biHeight < 0 ? -bih->biHeight : bih->biHeight;
            if (want.width) {
                const bool ranged = caps->MaxOutputSize.cx > 0 && caps->MaxOutputSize.cy > 0;
                const bool fits = ranged ? want.width >= caps->MinOutputSize.cx && want.width <= caps->MaxOutputSize.cx &&
                                               want.height >= caps->MinOutputSize.cy &&
                                               want.height <= caps->MaxOutputSize.cy
                                         : want.width == bih->biWidth && want.height == bi_height;
                if (!fits) continue;
            }
            if (want.interval) {
                const bool ranged = caps->MinFrameInterval > 0 && caps->MaxFrameInterval > 0;
                // A camera that lists no rates (some virtual ones): its own, near enough.
                const bool fits = ranged ? want.interval >= caps->MinFrameInterval &&
                                               want.interval <= caps->MaxFrameInterval
                                         : *interval > 0 && std::llabs(*interval - want.interval) * 100 <= *interval;
                const REFERENCE_TIME fastest = ranged ? caps->MinFrameInterval : *interval;
                const bool slower = fastest > 0 && want.interval > fastest;
                if (pass == 0 ? !fits : (fits || !slower)) continue;
            }
            Layout layout;
            const bool raw = layout_of(mt.mt->subtype, layout);
            if (!want.formats.empty()) {
                if (!raw || std::find(want.formats.begin(), want.formats.end(), layout) == want.formats.end()) continue;
            } else if (!raw) {
                compressed = true;
                continue;
            }
            // This mode: at the size and rate asked.
            if (want.width) {
                bih->biWidth = want.width;
                bih->biHeight = bih->biHeight < 0 ? -want.height : want.height;
                SetRectEmpty(source);
                SetRectEmpty(target);
                Frame shape;
                if (shape_of(*mt.mt, shape)) {
                    bih->biSizeImage = static_cast<DWORD>(bytes_of(shape));
                    mt.mt->lSampleSize = bih->biSizeImage;
                }
            }
            if (want.interval) *interval = want.interval;
            hr = config->SetFormat(mt.mt);
            if (SUCCEEDED(hr)) {
                chosen.reset(mt.release());
                return Outcome::opened;
            }
            if (refused.empty()) refused = "it refused the mode (" + hr_text(hr) + ")";
        }
        if (!refused.empty()) {
            why = refused;
            return Outcome::refused;
        }
        if (compressed) {
            why = "that mode is compressed";
            return Outcome::not_raw;
        }
        why = "no such mode";
        return Outcome::refused;
    }

    void describe(const AM_MEDIA_TYPE &mt) {
        Frame shape;
        if (shape_of(mt, shape)) {
            width = shape.width;
            height = shape.height;
            format = ffmpeg_name(shape.layout);
        }
        REFERENCE_TIME interval = 0;
        if (header_of(mt, nullptr, &interval) && interval > 0) fps = 10000000.0 / static_cast<double>(interval);
        colors = colors_of(mt);
    }

    // The graph's news: the camera unplugged, or its driver gave up.
    void watch_events() {
        if (!events_ || !lost_.empty()) return;
        long code = 0;
        LONG_PTR one = 0, two = 0;
        while (events_->GetEvent(&code, &one, &two, 0) == S_OK) {
            if (code == EC_DEVICE_LOST && two == 0) lost_ = "the camera was unplugged";
            else if (code == EC_ERRORABORT || code == EC_ERRORABORTEX)
                lost_ = "the camera stopped (" + hr_text(static_cast<HRESULT>(one)) + ")";
            else if (code == EC_STREAM_ERROR_STOPPED) lost_ = "the camera stopped sending pictures";
            events_->FreeEventParams(code, one, two);
        }
    }

    bool com_ = false;
    std::shared_ptr<Shared> shared_;
    Com<IBaseFilter> camera_;
    Com<IPin> pin_;
    Com<IGraphBuilder> graph_;
    Com<IMediaControl> control_;
    Com<IMediaEvent> events_;
    Sink *sink_ = nullptr;
    std::string lost_;
};

}  // namespace

bool reader_takes(const std::string &name, const std::string &options) {
    Want want;
    std::string why;
    std::wstring wanted;
    return device_name(name, wanted) && parse_options(options, want, why);
}

std::unique_ptr<Reader> open_reader(const std::string &name, const std::string &options, double gap, Outcome &outcome,
                                    std::string &why) {
    why.clear();
    try {
        auto reader = std::make_unique<DShowReader>();
        outcome = reader->open(name, options, gap, why);
        if (outcome == Outcome::opened) return reader;
    } catch (const std::bad_alloc &) {
        outcome = Outcome::broken;
        why = "out of memory";
    }
    return nullptr;
}

}  // namespace sc::cam

#endif  // _WIN32
