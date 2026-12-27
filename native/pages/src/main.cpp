// SprigCastPages: SprigCast's web page leaves, drawn by CEF (Chromium Embedded Framework, BSD licence) off screen.
//
// One program for every page, started by SprigCast (app/browser_helper.py RemoteHost) exactly like the Qt helper it
// replaces, and spoken to the same way:
//   SprigCast -> here: one JSON object per line on stdin. op = open | close | pause | reload | state | eval | quit
//                      (memory and interact are accepted and ignored for now).
//   here -> SprigCast: messages on stdout, each u32 header length, u32 payload length (little-endian), the JSON
//                      header, then the payload. kind = frames | sound | sound_on | note | console | result | log.
// A page's pictures go in a shared memory block laid out like browser_helper.FrameSlot (HEADER 64 bytes: seq u64,
// w, h, slot, texture u32; slot size u64 at 32; two slots after), RGBA, not premultiplied, as Qt's grab gave them.
// Its sound comes straight from Chromium (CefAudioHandler): float32 stereo 48 kHz, every frame of the page, iframes
// too, with no script in the page.
//
// SprigCast works out everything page-specific (address, scripts, size, rate, sound) in Python
// (app/cef_pages.page_spec) and sends it in "page" with each open, so this program holds no SprigCast rules of its
// own beyond drawing, sound and keeping a page alive.
#include <algorithm>
#include <cctype>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <string>
#include <thread>
#include <vector>

#if defined(_WIN32)
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

#include "include/base/cef_callback.h"
#include "include/cef_app.h"
#if defined(_WIN32)
#include "include/cef_sandbox_win.h"
#endif
#include "include/cef_browser.h"
#include "include/cef_client.h"
#include "include/cef_command_line.h"
#include "include/cef_devtools_message_observer.h"
#include "include/cef_parser.h"
#include "include/cef_request_context.h"
#include "include/cef_resource_request_handler.h"
#include "include/cef_stream.h"
#include "include/cef_urlrequest.h"
#include "include/cef_version.h"
#include "include/wrapper/cef_closure_task.h"
#include "include/wrapper/cef_helpers.h"

// SprigCastPages.app's own folder on the Mac (main_mac.mm finds it), empty elsewhere.
extern std::string g_mac_bundle;

namespace {

constexpr int kRate = 48000;
constexpr size_t kHeader = 64;
constexpr size_t kSlotBytesAt = 32;
constexpr int kMostFps = 60;  // CEF's own top rate for pages drawn off screen
constexpr int kErrorsLogged = 3;  // console errors logged straight after each load (as browser_host.ERRORS_LOGGED)
constexpr int kErrorsMost = 30;
constexpr double kErrorsLaterS = 20.0;

// ---- The pipe to SprigCast ---------------------------------------------------------------------------------------

std::mutex g_out_lock;
#if defined(_WIN32)
HANDLE g_out = INVALID_HANDLE_VALUE;
#else
int g_out = -1;
#endif

bool WriteAll(const char* data, size_t n) {
  while (n) {
#if defined(_WIN32)
    DWORD wrote = 0;
    if (!WriteFile(g_out, data, static_cast<DWORD>(std::min<size_t>(n, 1 << 20)), &wrote, nullptr) || !wrote)
      return false;
#else
    ssize_t wrote = write(g_out, data, n);
    if (wrote <= 0) return false;
#endif
    data += wrote;
    n -= static_cast<size_t>(wrote);
  }
  return true;
}

void Emit(const std::string& header, const void* payload = nullptr, size_t size = 0) {
  uint32_t lengths[2] = {static_cast<uint32_t>(header.size()), static_cast<uint32_t>(size)};
  std::lock_guard<std::mutex> lock(g_out_lock);
  if (WriteAll(reinterpret_cast<const char*>(lengths), sizeof lengths) && WriteAll(header.data(), header.size()) &&
      size)
    WriteAll(static_cast<const char*>(payload), size);
}

std::string Quote(const std::string& text) {
  std::string out = "\"";
  for (unsigned char c : text) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (c < 0x20) {
          char buf[8];
          std::snprintf(buf, sizeof buf, "\\u%04x", c);
          out += buf;
        } else {
          out += static_cast<char>(c);
        }
    }
  }
  return out + "\"";
}

void Log(int level, const std::string& text) {  // level as Python's logging: 20 info, 30 warning, 40 error
  Emit("{\"kind\":\"log\",\"level\":" + std::to_string(level) + ",\"text\":" + Quote(text) + "}");
}

double Now() {
  using namespace std::chrono;
  return duration<double>(steady_clock::now().time_since_epoch()).count();
}

// ---- One page's pictures in shared memory (browser_helper.FrameSlot) -------------------------------------------

class FrameBlock {
 public:
  static FrameBlock* Make(const std::string& name, size_t pixels) {
    size_t size = kHeader + 2 * pixels * 4;
    uint8_t* at = nullptr;
#if defined(_WIN32)
    HANDLE map = CreateFileMappingA(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE,
                                    static_cast<DWORD>(static_cast<uint64_t>(size) >> 32),
                                    static_cast<DWORD>(size & 0xffffffffu), name.c_str());
    if (!map) return nullptr;
    at = static_cast<uint8_t*>(MapViewOfFile(map, FILE_MAP_ALL_ACCESS, 0, 0, size));
    if (!at) {
      CloseHandle(map);
      return nullptr;
    }
#else
    std::string path = "/" + name;  // Python's SharedMemory(name) opens "/" + name
    int fd = shm_open(path.c_str(), O_CREAT | O_EXCL | O_RDWR, 0600);
    if (fd < 0) return nullptr;
    if (ftruncate(fd, static_cast<off_t>(size)) != 0) {
      close(fd);
      shm_unlink(path.c_str());
      return nullptr;
    }
    void* got = mmap(nullptr, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (got == MAP_FAILED) {
      shm_unlink(path.c_str());
      return nullptr;
    }
    at = static_cast<uint8_t*>(got);
#endif
    auto* block = new FrameBlock();
    block->name_ = name;
    block->at_ = at;
    block->size_ = size;
    block->capacity_ = pixels * 4;
#if defined(_WIN32)
    block->map_ = map;
#endif
    std::memset(at, 0, kHeader);
    uint64_t capacity = block->capacity_;
    std::memcpy(at + kSlotBytesAt, &capacity, 8);
    return block;
  }

  ~FrameBlock() {
#if defined(_WIN32)
    UnmapViewOfFile(at_);
    CloseHandle(map_);
#else
    munmap(at_, size_);
    shm_unlink(("/" + name_).c_str());
#endif
  }

  const std::string& name() const { return name_; }
  size_t capacity() const { return capacity_; }

  // CEF paints BGRA with the colour premultiplied by alpha; SprigCast takes RGBA as it is (straight alpha).
  // Only what changed is turned round: Chromium's changed parts of this paint, and of the paint before it (the slot
  // written now last held the picture from two paints ago). Turning every pixel of two 1080p pages round at 60 fps
  // was most of the helper's own CPU (Dew, 0.7 build 4: 3.4% at 60 fps, 1.7% at 30).
  void Whole() { whole_left_ = 2; }

  void Write(const uint8_t* bgra, int w, int h, const std::vector<CefRect>& changed) {
    size_t bytes = static_cast<size_t>(w) * h * 4;
    if (bytes > capacity_) return;
    uint64_t seq;
    std::memcpy(&seq, at_, 8);
    ++seq;
    uint32_t slot = static_cast<uint32_t>(seq % 2);
    uint8_t* out = at_ + kHeader + slot * capacity_;
    std::vector<CefRect> now;
    for (const CefRect& r : changed) {
      int x0 = std::max(0, r.x), y0 = std::max(0, r.y);
      int x1 = std::min(w, r.x + r.width), y1 = std::min(h, r.y + r.height);
      if (x1 > x0 && y1 > y0) now.emplace_back(x0, y0, x1 - x0, y1 - y0);
    }
    // One rectangle around this paint's and the last paint's changed parts, turned once: particles all over a
    // page change most of it each paint, and turning both lists of parts did that work twice (Dew, 0.7 build 5:
    // the helper's main process 3.4% -> 4.7% on the user's two Ending Soon pages). SPRIGCAST_PAGES_WHOLE=1
    // turns the whole picture every paint, as before (to compare).
    static const bool always_whole = [] {
      const char* v = std::getenv("SPRIGCAST_PAGES_WHOLE");
      return v && *v && *v != '0';
    }();
    if (always_whole || whole_left_ > 0 || w != last_w_ || h != last_h_ || now.empty()) {
      Turn(bgra, out, w, 0, 0, w, h);  // (no changed parts given: all of it, to be safe)
      whole_left_ = std::max(0, whole_left_ - 1);
      if (w != last_w_ || h != last_h_) whole_left_ = 1;  // the other slot still has the old size's picture
      if (now.empty()) now.emplace_back(0, 0, w, h);
    } else {
      int x0 = w, y0 = h, x1 = 0, y1 = 0;
      for (const auto* list : {&now, &before_})
        for (const CefRect& r : *list) {
          x0 = std::min(x0, r.x), y0 = std::min(y0, r.y);
          x1 = std::max(x1, r.x + r.width), y1 = std::max(y1, r.y + r.height);
        }
      if (x1 > x0 && y1 > y0) Turn(bgra, out, w, x0, y0, x1 - x0, y1 - y0);
    }
    before_ = std::move(now);
    last_w_ = w, last_h_ = h;
    uint32_t sizes[4] = {static_cast<uint32_t>(w), static_cast<uint32_t>(h), slot, 0};
    std::memcpy(at_ + 8, sizes, sizeof sizes);
    std::atomic_thread_fence(std::memory_order_release);
    std::memcpy(at_, &seq, 8);  // last: SprigCast reads the counter first
  }

 private:
  // One rectangle, BGRA premultiplied to RGBA straight; a table in place of a division for each part-seen pixel.
  static void Turn(const uint8_t* bgra, uint8_t* rgba, int w, int x, int y, int cw, int ch) {
    static const std::vector<uint8_t> straight = [] {
      std::vector<uint8_t> table(256 * 256, 0);
      for (uint32_t a = 1; a < 256; ++a)
        for (uint32_t c = 0; c < 256; ++c) table[a * 256 + c] = static_cast<uint8_t>(std::min<uint32_t>(255, (c * 255u + a / 2) / a));
      return table;
    }();
    const uint8_t* un = straight.data();
    for (int row = y; row < y + ch; ++row) {
      size_t at = (static_cast<size_t>(row) * w + x) * 4;
      const uint8_t* in = bgra + at;
      uint8_t* out = rgba + at;
      for (int i = 0; i < cw; ++i, in += 4, out += 4) {
        uint32_t a = in[3];
        if (a == 255) {
          out[0] = in[2], out[1] = in[1], out[2] = in[0], out[3] = 255;
        } else if (a == 0) {  // (most of a see-through page)
          std::memset(out, 0, 4);
        } else {
          const uint8_t* t = un + a * 256;
          out[0] = t[in[2]], out[1] = t[in[1]], out[2] = t[in[0]], out[3] = static_cast<uint8_t>(a);
        }
      }
    }
  }

  int whole_left_ = 2;  // both slots get a whole picture first
  int last_w_ = 0, last_h_ = 0;
  std::vector<CefRect> before_;  // the last paint's changed parts

  std::string name_;
  uint8_t* at_ = nullptr;
  size_t size_ = 0;
  size_t capacity_ = 0;
#if defined(_WIN32)
  HANDLE map_ = nullptr;
#endif
};

int g_blocks_made = 0;
int Pid() {
#if defined(_WIN32)
  return static_cast<int>(GetCurrentProcessId());
#else
  return static_cast<int>(getpid());
#endif
}

// ---- What window.sprigcast says (as browser_host.BrowserHost.page_state) ------------------------------------------

CefRefPtr<CefDictionaryValue> g_state;  // the window's state as SprigCast last sent it

std::string PageState(const std::string& id, bool visible) {
  CefRefPtr<CefDictionaryValue> state = g_state ? g_state : CefDictionaryValue::Create();
  CefRefPtr<CefDictionaryValue> blooms =
      state->GetType("blooms") == VTYPE_DICTIONARY ? state->GetDictionary("blooms")->Copy(false)
                                                   : CefDictionaryValue::Create();
  std::string shape;
  if (state->GetType("shapes") == VTYPE_DICTIONARY) shape = state->GetDictionary("shapes")->GetString(id).ToString();
  if (shape.empty()) {
    CefDictionaryValue::KeyList keys;
    blooms->GetKeys(keys);
    if (!keys.empty()) shape = keys.front().ToString();
  }
  CefRefPtr<CefDictionaryValue> now = CefDictionaryValue::Create();
  now->SetString("bloom", blooms->GetType(shape) == VTYPE_STRING ? blooms->GetString(shape) : CefString(""));
  now->SetDictionary("blooms", blooms);
  now->SetString("shape", shape);
  now->SetBool("streaming", state->GetType("streaming") == VTYPE_BOOL && state->GetBool("streaming"));
  now->SetBool("recording", state->GetType("recording") == VTYPE_BOOL && state->GetBool("recording"));
  now->SetBool("visible", visible);
  CefRefPtr<CefValue> value = CefValue::Create();
  value->SetDictionary(now);
  return CefWriteJSON(value, JSON_WRITER_DEFAULT).ToString();
}

// ---- Page sign-in requests (app/page_requests.py): what a page's Google sign-ins send ---------------------------
// For pages that work elsewhere but say "auth/requests-from-referer-<empty>-are-blocked" here (Sound Alerts). Only
// scheme + host of each address (paths and queries hold keys and ids). A page address's first 4 lines, 40 in all,
// then a line whenever what its sign-ins send changes (200 of those). SPRIGCAST_PAGE_REQUESTS_OFF=1 leaves it out.

bool IsSignInHost(const std::string& host) {
  return host == "identitytoolkit.googleapis.com" || host == "securetoken.googleapis.com" ||
         host == "firebaseinstallations.googleapis.com";
}

std::string OriginOf(const std::string& address) {  // 'https://a.com/x?y' -> 'https://a.com'; '' -> '-'
  size_t at = address.find("://");
  if (at == std::string::npos)
    return address.empty() ? "-" : address.substr(0, std::min<size_t>(40, address.find('/')));
  std::string rest = address.substr(at + 3);
  rest = rest.substr(0, rest.find_first_of("/?#"));
  size_t user = rest.rfind('@');
  if (user != std::string::npos) rest = rest.substr(user + 1);
  return rest.empty() ? "-" : address.substr(0, at) + "://" + rest;
}

std::string HostOf(const std::string& address) {
  std::string origin = OriginOf(address);
  size_t at = origin.find("://");
  return at == std::string::npos ? std::string() : origin.substr(at + 3);
}

std::string PathOf(const std::string& address) {  // the path alone, no query
  size_t at = address.find("://");
  if (at == std::string::npos) return {};
  size_t slash = address.find('/', at + 3);
  if (slash == std::string::npos) return {};
  std::string path = address.substr(slash);
  return path.substr(0, std::min<size_t>(60, path.find_first_of("?#")));
}

#if defined(_WIN32)
const bool g_watch_sign_ins = GetEnvironmentVariableA("SPRIGCAST_PAGE_REQUESTS_OFF", nullptr, 0) == 0;
#else
const bool g_watch_sign_ins = std::getenv("SPRIGCAST_PAGE_REQUESTS_OFF") == nullptr;
#endif
bool IsYouTubeEmbed(const std::string& address) {
  std::string host = HostOf(address);
  if (host.rfind("www.", 0) == 0) host = host.substr(4);
  if (host != "youtube.com" && host != "youtube-nocookie.com" && host != "m.youtube.com") return false;
  return PathOf(address).rfind("/embed/", 0) == 0;
}

std::mutex g_sign_ins_lock;
std::map<std::string, int> g_sign_ins_by_page;
std::map<std::string, std::string> g_sign_ins_last;
int g_sign_ins_total = 0, g_sign_ins_changes = 0;

bool SignInWorthWriting(const std::string& page, const std::string& sent) {
  std::lock_guard<std::mutex> lock(g_sign_ins_lock);
  auto last = g_sign_ins_last.find(page);
  bool changed = last != g_sign_ins_last.end() && last->second != sent;
  g_sign_ins_last[page] = sent;
  if (changed && g_sign_ins_changes < 200) {
    ++g_sign_ins_changes;
    return true;
  }
  if (g_sign_ins_total >= 40 || g_sign_ins_by_page[page] >= 4) return false;
  ++g_sign_ins_by_page[page];
  ++g_sign_ins_total;
  return true;
}

// ---- Page videos (app/page_video.py): MP4s this Chromium can't play go by SprigCast's converter ----------------

std::mutex g_videos_lock;
std::string g_videos_base;  // "http://127.0.0.1:<port>/<secret>/v?u=", empty while SprigCast has no converter
int g_videos_port = 0;

std::string Lower(std::string text) {
  for (char& c : text) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  return text;
}

bool EndsWith(const std::string& text, const char* end) {
  size_t n = std::strlen(end);
  return text.size() >= n && text.compare(text.size() - n, n, end) == 0;
}

std::string Escape(const std::string& text) {  // as Python's urllib.parse.quote(url, safe="")
  static const char* hex = "0123456789ABCDEF";
  std::string out;
  for (unsigned char c : text) {
    if (std::isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') {
      out += static_cast<char>(c);
    } else {
      out += '%';
      out += hex[c >> 4];
      out += hex[c & 15];
    }
  }
  return out;
}

bool LooksMp4File(const std::string& url) {
  CefURLParts parts;
  if (!CefParseURL(url, parts)) return false;
  std::string path = CefURIDecode(CefString(&parts.path), true, UU_SPACES).ToString();
#if defined(_WIN32)
  if (path.size() > 2 && path[0] == '/' && path[2] == ':') path = path.substr(1);
#endif
  FILE* f = std::fopen(path.c_str(), "rb");
  if (!f) return false;
  unsigned char head[12] = {0};
  size_t got = std::fread(head, 1, sizeof head, f);
  std::fclose(f);
  if (got < 8) return false;
  std::string box(reinterpret_cast<char*>(head) + 4, 4);
  return box == "ftyp" || box == "moov" || box == "mdat" || box == "free" || box == "wide" || box == "skip";
}

// The same choice as page_video.wanted(): MP4s by name anywhere, anything on this computer's own servers (overlay
// apps keep clips under names without a file type), never the converter itself.
std::string VideoRoute(const std::string& url) {
  std::string base;
  int port;
  {
    std::lock_guard<std::mutex> lock(g_videos_lock);
    base = g_videos_base;
    port = g_videos_port;
  }
  if (base.empty()) return std::string();
  CefURLParts parts;
  if (!CefParseURL(url, parts)) return std::string();
  std::string scheme = Lower(CefString(&parts.scheme).ToString());
  std::string host = Lower(CefString(&parts.host).ToString());
  std::string path = Lower(CefURIDecode(CefString(&parts.path), true, UU_SPACES).ToString());
  int url_port = std::atoi(CefString(&parts.port).ToString().c_str());
  if (scheme != "http" && scheme != "https" && scheme != "file") return std::string();
  bool local = host == "127.0.0.1" || host == "localhost" || host == "[::1]" || host == "::1";
  if (local && url_port == port) return std::string();
  bool mp4 = EndsWith(path, ".mp4") || EndsWith(path, ".m4v") || EndsWith(path, ".mov") || EndsWith(path, ".m4a");
  if (scheme == "file") return mp4 && LooksMp4File(url) ? base + Escape(url) : std::string();
  if (mp4) return base + Escape(url);
  for (const char* plays : {".webm", ".mp3", ".ogg", ".oga", ".opus", ".wav", ".flac", ".m3u8", ".mpd", ".ts", ".aac"})
    if (EndsWith(path, plays)) return std::string();
  return local ? base + Escape(url) : std::string();
}

// URLs the converter said go as they are (not MP4, or plays here): from then on they load from where the page asked.
std::set<std::string> g_video_pass;

// A page's MP4 is answered here, in this program, from what the converter gives (the WebM it made, or the page's own
// file). It used to be a redirect to http://127.0.0.1, but on an https page Chromium turns that redirect into https
// (mixed content upgrade) and the clip failed: "Format error" (Break & End Guard's raid clip, build 17). Answering in
// place keeps the page's own address, so no upgrade, no Local Network Access question.
class VideoAnswer : public CefURLRequestClient {
 public:
  explicit VideoAnswer(std::function<void(std::string)> done) : done_(std::move(done)) {}
  void OnRequestComplete(CefRefPtr<CefURLRequest> request) override {
    bool ok = request->GetRequestStatus() == UR_SUCCESS && request->GetResponse() &&
              request->GetResponse()->GetStatus() == 200;
    auto done = std::move(done_);
    if (done) done(ok ? body_ : std::string());
  }
  void OnUploadProgress(CefRefPtr<CefURLRequest>, int64_t, int64_t) override {}
  void OnDownloadProgress(CefRefPtr<CefURLRequest>, int64_t, int64_t) override {}
  void OnDownloadData(CefRefPtr<CefURLRequest>, const void* data, size_t size) override {
    if (body_.size() < 8192) body_.append(static_cast<const char*>(data), size);
  }
  bool GetAuthCredentials(bool, const CefString&, int, const CefString&, const CefString&,
                          CefRefPtr<CefAuthCallback>) override {
    return false;
  }

 private:
  std::function<void(std::string)> done_;
  std::string body_;
  IMPLEMENT_REFCOUNTING(VideoAnswer);
};

class VideoHandler : public CefResourceHandler {
 public:
  VideoHandler(std::string url, std::string ask) : url_(std::move(url)), ask_(std::move(ask)) {}

  bool Open(CefRefPtr<CefRequest> request, bool& handle_request, CefRefPtr<CefCallback> callback) override {
    handle_request = false;
    CefRequest::HeaderMap headers;
    request->GetHeaderMap(headers);
    for (const auto& [name, value] : headers) {
      if (Lower(name.ToString()) == "range") range_ = Lower(value.ToString());
    }
    CefRefPtr<CefRequest> ask = CefRequest::Create();
    ask->SetURL(ask_);
    ask->SetMethod("GET");
    ask->SetFlags(UR_FLAG_SKIP_CACHE | UR_FLAG_DISABLE_CACHE);
    CefRefPtr<VideoHandler> self = this;
    // (Open runs on a stream worker; CefURLRequest is made on a CEF thread: the UI thread, where it answers too.)
    CefPostTask(TID_UI, base::BindOnce(
                            [](CefRefPtr<VideoHandler> handler, CefRefPtr<CefRequest> question,
                               CefRefPtr<CefCallback> go_on) {
                              if (handler->cancelled_) {
                                go_on->Cancel();
                                return;
                              }
                              handler->lookup_ = CefURLRequest::Create(
                                  question, new VideoAnswer([handler, go_on](std::string answer) {
                                    handler->Answered(answer);
                                    go_on->Continue();
                                  }),
                                  nullptr);
                            },
                            self, ask, callback));
    return true;
  }

  void GetResponseHeaders(CefRefPtr<CefResponse> response, int64_t& response_length,
                          CefString& redirect) override {
    if (!reader_) {  // as it is: from where the page asked (no longer answered here)
      {
        std::lock_guard<std::mutex> lock(g_videos_lock);
        g_video_pass.insert(url_);
      }
      redirect = url_;
      response_length = 0;
      return;
    }
    CefResponse::HeaderMap headers;
    headers.insert({"Access-Control-Allow-Origin", "*"});
    headers.insert({"Accept-Ranges", "bytes"});
    headers.insert({"Cache-Control", "no-store"});
    response->SetMimeType(mime_.empty() ? "video/webm" : mime_);
    int64_t last = size_ - 1;
    if (first_ > 0 || ranged_) {
      if (range_last_ >= 0 && range_last_ < last) last = range_last_;
      headers.insert({"Content-Range", "bytes " + std::to_string(first_) + "-" + std::to_string(last) + "/" +
                                           std::to_string(size_)});
      response->SetStatus(206);
      response->SetStatusText("Partial Content");
    } else {
      response->SetStatus(200);
      response->SetStatusText("OK");
    }
    response->SetHeaderMap(headers);
    response_length = std::max<int64_t>(0, last - first_ + 1);
    left_ = response_length;
  }

  bool Skip(int64_t bytes, int64_t& skipped, CefRefPtr<CefResourceSkipCallback>) override {
    if (!reader_ || reader_->Seek(bytes, SEEK_CUR) != 0) {
      skipped = -2;
      return false;
    }
    first_ += bytes;
    skipped = bytes;
    return true;
  }

  bool Read(void* out, int want, int& got, CefRefPtr<CefResourceReadCallback>) override {
    got = 0;
    if (!reader_ || left_ <= 0) return false;
    size_t n = reader_->Read(out, 1, static_cast<size_t>(std::min<int64_t>(want, left_)));
    got = static_cast<int>(n);
    left_ -= static_cast<int64_t>(n);
    return n > 0;
  }

  void Cancel() override {
    cancelled_ = true;
    CefRefPtr<VideoHandler> self = this;
    CefPostTask(TID_UI, base::BindOnce([](CefRefPtr<VideoHandler> handler) {
                  if (handler->lookup_) handler->lookup_->Cancel();
                }, self));
  }

 private:
  // The converter's answer: "file\n<mime>\n<path>" (play this file) or anything else (as it is)
  void Answered(const std::string& answer) {  // (on the UI thread, before Skip, headers and Read)
    lookup_ = nullptr;
    if (answer.rfind("file\n", 0) != 0) return;
    size_t a = 5, b = answer.find('\n', a);
    if (b == std::string::npos) return;
    mime_ = answer.substr(a, b - a);
    std::string path = answer.substr(b + 1);
    while (!path.empty() && (path.back() == '\n' || path.back() == '\r')) path.pop_back();
    CefRefPtr<CefStreamReader> reader = CefStreamReader::CreateForFile(path);
    if (!reader || reader->Seek(0, SEEK_END) != 0) return;
    size_ = reader->Tell();
    if (size_ <= 0 || reader->Seek(0, SEEK_SET) != 0) return;
    reader_ = reader;
    // "bytes=N-M": the end is ours to say in Content-Range (Chromium skips to N before the headers)
    if (range_.rfind("bytes=", 0) == 0) {
      ranged_ = true;
      size_t dash = range_.find('-');
      if (dash != std::string::npos && dash + 1 < range_.size() && range_.find(',') == std::string::npos)
        range_last_ = std::atoll(range_.c_str() + dash + 1);
    }
  }

  std::string url_, ask_, range_, mime_;
  std::atomic<bool> cancelled_{false};
  CefRefPtr<CefURLRequest> lookup_;  // (on the UI thread)
  CefRefPtr<CefStreamReader> reader_;
  int64_t size_ = 0, first_ = 0, left_ = 0, range_last_ = -1;
  bool ranged_ = false;
  IMPLEMENT_REFCOUNTING(VideoHandler);
};

// ---- What a page is to be (cef_pages.page_spec) ---------------------------------------------------------------

struct Spec {
  std::string url;
  int width = 800, height = 600, fps = 30;
  double scale = 1.0;  // a panel on a 150% screen is drawn at 1.5x its size, sharp
  bool popups_here = false;  // a web panel opens a page's new windows (sign-ins) in place, never a hidden window
  bool mute = false, to_mixer = true;
  std::vector<std::string> scripts;  // run in each new document before its own, in order

  static Spec From(CefRefPtr<CefDictionaryValue> d) {
    Spec s;
    if (!d) return s;
    s.url = d->GetString("url").ToString();
    if (d->GetType("width") == VTYPE_INT) s.width = std::max(1, d->GetInt("width"));
    if (d->GetType("height") == VTYPE_INT) s.height = std::max(1, d->GetInt("height"));
    if (d->GetType("fps") == VTYPE_INT) s.fps = std::clamp(d->GetInt("fps"), 1, kMostFps);
    if (d->GetType("mute") == VTYPE_BOOL) s.mute = d->GetBool("mute");
    if (d->GetType("scale") == VTYPE_DOUBLE) s.scale = std::clamp(d->GetDouble("scale"), 0.5, 4.0);
    if (d->GetType("scale") == VTYPE_INT) s.scale = std::clamp(static_cast<double>(d->GetInt("scale")), 0.5, 4.0);
    if (d->GetType("popups_here") == VTYPE_BOOL) s.popups_here = d->GetBool("popups_here");
    if (d->GetType("to_mixer") == VTYPE_BOOL) s.to_mixer = d->GetBool("to_mixer");
    if (d->GetType("scripts") == VTYPE_LIST) {
      CefRefPtr<CefListValue> list = d->GetList("scripts");
      for (size_t i = 0; i < list->GetSize(); ++i) s.scripts.push_back(list->GetString(i).ToString());
    }
    return s;
  }

  // A new address, new scripts or the sound's road changing need the page made again; the rest is changed live.
  bool NeedsNewPage(const Spec& old) const { return url != old.url || scripts != old.scripts || to_mixer != old.to_mixer; }
};

class Page;
std::map<std::string, CefRefPtr<Page>> g_pages;
std::map<int, CefRefPtr<Page>> g_closing;  // browsers asked to close, until CEF says they have
bool g_quitting = false;
void MaybeQuit();

// ---- One page ------------------------------------------------------------------------------------------------

class Page : public CefClient,
             public CefRenderHandler,
             public CefAudioHandler,
             public CefDisplayHandler,
             public CefLifeSpanHandler,
             public CefLoadHandler,
             public CefRequestHandler,
             public CefResourceRequestHandler,
             public CefJSDialogHandler,
             public CefPermissionHandler,
             public CefDevToolsMessageObserver {
 public:
  Page(std::string id, Spec spec) : id_(std::move(id)), spec_(std::move(spec)) {}

  void Create() {
    CefWindowInfo info;
    info.SetAsWindowless(kNullWindowHandle);
    CefBrowserSettings settings;
    settings.windowless_frame_rate = spec_.fps;
    settings.background_color = 0;  // see-through where the page draws nothing
    // about:blank first: the page's scripts are given to Chromium (DevTools) before its own address loads.
    CefBrowserHost::CreateBrowser(info, this, "about:blank", settings, nullptr, nullptr);
  }

  void Apply(const Spec& spec) {
    Spec old = spec_;
    spec_ = spec;
    if (!browser_) return;  // made in a moment with the new spec (OnAfterCreated)
    auto host = browser_->GetHost();
    if (spec.scale != old.scale) host->NotifyScreenInfoChanged();
    if (spec.width != old.width || spec.height != old.height || spec.scale != old.scale) host->WasResized();
    if (spec.fps != old.fps) host->SetWindowlessFrameRate(spec.fps);
    Mute();
  }

  void Pause(bool paused) {
    if (paused == paused_) return;
    paused_ = paused;
    if (!browser_) return;
    // Hidden like a background tab: Chromium stops painting it and slows its timers, connections stay open.
    browser_->GetHost()->WasHidden(paused);
    Run(std::string("window.__sprigcastVisible && window.__sprigcastVisible(") + (paused ? "false" : "true") + ")");
    if (!paused) browser_->GetHost()->Invalidate(PET_VIEW);
  }

  void Reload() {
    if (!browser_) return;
    Log(20, "browser source " + id_ + ": loading the page again");
    browser_->ReloadIgnoreCache();
  }

  void PushState() { Run("window.__sprigcastSet && window.__sprigcastSet(" + PageState(id_, !paused_) + ")"); }

  void Eval(int ask, const std::string& code) {
    if (!browser_) {
      Emit("{\"kind\":\"result\",\"id\":" + Quote(id_) + ",\"ask\":" + std::to_string(ask) + ",\"ok\":false}");
      return;
    }
    CefRefPtr<CefDictionaryValue> params = CefDictionaryValue::Create();
    params->SetString("expression", code);
    params->SetBool("returnByValue", true);
    params->SetBool("awaitPromise", true);
    int message = browser_->GetHost()->ExecuteDevToolsMethod(0, "Runtime.evaluate", params);
    if (message) evals_[message] = ask;
  }

  // A click, key or scroll from a window showing this page (Interact, a web panel): x, y in the page's own units.
  void Input(CefRefPtr<CefDictionaryValue> m) {
    if (!browser_) return;
    auto host = browser_->GetHost();
    auto num = [&](const char* key) {
      return m->GetType(key) == VTYPE_INT ? m->GetInt(key) : m->GetType(key) == VTYPE_DOUBLE ? static_cast<int>(m->GetDouble(key)) : 0;
    };
    std::string type = m->GetString("type").ToString();
    CefMouseEvent mouse;
    mouse.x = num("x");
    mouse.y = num("y");
    mouse.modifiers = static_cast<uint32_t>(num("mods"));
    if (type == "move" || type == "leave") {
      host->SendMouseMoveEvent(mouse, type == "leave");
    } else if (type == "down" || type == "up") {
      int b = num("button");
      host->SendMouseClickEvent(mouse, b == 2 ? MBT_RIGHT : b == 1 ? MBT_MIDDLE : MBT_LEFT, type == "up",
                                std::max(1, num("clicks")));
    } else if (type == "wheel") {
      host->SendMouseWheelEvent(mouse, num("dx"), num("dy"));
    } else if (type == "focus") {
      host->SetFocus(m->GetType("on") == VTYPE_BOOL && m->GetBool("on"));
    } else if (type == "key") {
      CefKeyEvent key;
      std::string kind = m->GetString("kind").ToString();
      key.type = kind == "up" ? KEYEVENT_KEYUP : kind == "char" ? KEYEVENT_CHAR : KEYEVENT_RAWKEYDOWN;
      key.modifiers = static_cast<uint32_t>(num("mods"));
      key.windows_key_code = num("code");
      key.native_key_code = num("native");
      key.character = key.unmodified_character = static_cast<char16_t>(num("char"));
#if defined(_WIN32)
      // On Windows a typed letter (WM_CHAR) carries the letter itself here, not the key.
      if (key.type == KEYEVENT_CHAR) key.windows_key_code = num("char");
#endif
      host->SendKeyEvent(key);
    }
  }

  void Close(bool remake = false) {
    remake_ = remake;
    closing_ = true;
    if (retry_ && retry_->load()) retry_->store(false);
    if (browser_) {
      g_closing[browser_->GetIdentifier()] = this;
      browser_->GetHost()->CloseBrowser(true);
    }
    // The block goes once the browser has (OnBeforeClose): nothing paints into it after that.
  }

  // CefClient
  CefRefPtr<CefRenderHandler> GetRenderHandler() override { return this; }
  CefRefPtr<CefAudioHandler> GetAudioHandler() override { return this; }
  CefRefPtr<CefDisplayHandler> GetDisplayHandler() override { return this; }
  CefRefPtr<CefLifeSpanHandler> GetLifeSpanHandler() override { return this; }
  CefRefPtr<CefLoadHandler> GetLoadHandler() override { return this; }
  CefRefPtr<CefRequestHandler> GetRequestHandler() override { return this; }
  CefRefPtr<CefJSDialogHandler> GetJSDialogHandler() override { return this; }
  CefRefPtr<CefPermissionHandler> GetPermissionHandler() override { return this; }

  // CefRenderHandler
  void GetViewRect(CefRefPtr<CefBrowser>, CefRect& rect) override { rect = CefRect(0, 0, spec_.width, spec_.height); }

  bool GetScreenInfo(CefRefPtr<CefBrowser>, CefScreenInfo& info) override {
    info.device_scale_factor = static_cast<float>(spec_.scale);
    info.rect = info.available_rect = CefRect(0, 0, spec_.width, spec_.height);
    return true;
  }

  void OnPaint(CefRefPtr<CefBrowser>, PaintElementType type, const RectList& changed, const void* buffer, int w,
               int h) override {
    if (type != PET_VIEW || w <= 0 || h <= 0) return;
    if (closing_ || !showing_) {
      if (block_) block_->Whole();  // a paint not passed on: the next one's changed parts don't cover it
      return;
    }
    size_t pixels = static_cast<size_t>(w) * h;
    if (!block_ || pixels * 4 > block_->capacity()) {
      std::string name = "sprigcast-" + std::to_string(Pid()) + "-" + std::to_string(++g_blocks_made);
      FrameBlock* made = FrameBlock::Make(name, pixels);
      if (!made) {
        if (!block_failed_) Log(30, "browser source " + id_ + ": no shared memory for its pictures");
        block_failed_ = true;
        return;
      }
      delete block_;
      block_ = made;
      Emit("{\"kind\":\"frames\",\"id\":" + Quote(id_) + ",\"name\":" + Quote(name) + "}");
    }
    block_->Write(static_cast<const uint8_t*>(buffer), w, h, changed);
  }

  // CefAudioHandler: the page's sound straight from Chromium. Asked for each stream; false = it plays on the
  // desktop as a browser tab would (Sound in SprigCast off).
  bool GetAudioParameters(CefRefPtr<CefBrowser>, CefAudioParameters& params) override {
    if (!spec_.to_mixer) return false;
    params.channel_layout = CEF_CHANNEL_LAYOUT_STEREO;
    params.sample_rate = kRate;
    return true;
  }

  void OnAudioStreamStarted(CefRefPtr<CefBrowser>, const CefAudioParameters& params, int channels) override {
    channels_ = channels;
    // (A capture thread.) The capture holds the sound now: Chromium's own mute, kept on until here, can go.
    CefRefPtr<Page> self = this;
    CefPostTask(TID_UI, base::BindOnce([](CefRefPtr<Page> page) { page->Capturing(true); }, self));
    if (params.sample_rate != kRate)
      Log(30, "browser source " + id_ + ": its sound came at " + std::to_string(params.sample_rate) + " Hz");
  }

  void OnAudioStreamPacket(CefRefPtr<CefBrowser>, const float** data, int frames, int64_t) override {
    if (muted_.load() || closing_ || frames <= 0 || channels_ <= 0) return;
    std::vector<float> both(static_cast<size_t>(frames) * 2);
    const float* left = data[0];
    const float* right = channels_ > 1 ? data[1] : data[0];
    for (int i = 0; i < frames; ++i) both[2 * i] = left[i], both[2 * i + 1] = right[i];
    Emit(sound_header_, both.data(), both.size() * sizeof(float));
  }

  void OnAudioStreamStopped(CefRefPtr<CefBrowser>) override { Capturing(false); }  // (the UI thread)

  void OnAudioStreamError(CefRefPtr<CefBrowser> browser, const CefString& message) override {
    if (closing_ || g_quitting) return;  // the page (or the program) is ending: its sound ends with it
    // A page made again (a settings change: CSS, sound's road) ends its old browser's sound stream; Chromium says
    // so only after the new browser is up ("Socket closed unexpectedly"). That's the old page, not a fault.
    if (!browser_ || !browser || !browser->IsSame(browser_)) return;
    // Chromium starts the stream again when the page plays on (build 16: the sound came back each time), so this
    // is a note, not a warning.
    Log(20, "browser source " + id_ + ": its sound stream ended (" + message.ToString() +
                "); it starts again when the page plays sound");
  }

  // CefDisplayHandler
  bool OnConsoleMessage(CefRefPtr<CefBrowser>, cef_log_severity_t level, const CefString& message, const CefString&,
                        int) override {
    std::string text = message.ToString();
    if (text == "sprigcast:online-again") {  // ONLINE_JS: the internet was gone a while and came back
      Healed("the internet came back");
      if (browser_ && !closing_) browser_->ReloadIgnoreCache();
      return true;
    }
    if (text.rfind("sprigcast:", 0) == 0) {  // MEDIA_JS saying a video can't play: SprigCast words it
      Emit("{\"kind\":\"console\",\"id\":" + Quote(id_) + ",\"level\":" +
           (level >= LOGSEVERITY_ERROR ? "40" : "20") + ",\"text\":" + Quote(text.substr(0, 400)) + "}");
      return true;
    }
    if (level < LOGSEVERITY_ERROR) return true;
    // A page that fails says why only in its console; a page that keeps failing never fills the log.
    double now = Now();
    if (errors_ >= kErrorsMost) return true;
    if (errors_ >= kErrorsLogged && now - last_error_ < kErrorsLaterS) return true;
    if (!told_.insert(text.substr(0, 200)).second) return true;
    ++errors_;
    last_error_ = now;
    Emit("{\"kind\":\"console\",\"id\":" + Quote(id_) + ",\"level\":40,\"text\":" + Quote(text.substr(0, 400)) + "}");
    return true;
  }

  bool OnCursorChange(CefRefPtr<CefBrowser>, CefCursorHandle, cef_cursor_type_t type, const CefCursorInfo&) override {
    if (type != cursor_) {
      cursor_ = type;
      Emit("{\"kind\":\"cursor\",\"id\":" + Quote(id_) + ",\"type\":" + std::to_string(static_cast<int>(type)) + "}");
    }
    return true;
  }

  // CefLifeSpanHandler
  bool OnBeforePopup(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame>, int, const CefString& url, const CefString&,
                     cef_window_open_disposition_t, bool, const CefPopupFeatures&, CefWindowInfo&, CefRefPtr<CefClient>&,
                     CefBrowserSettings&, CefRefPtr<CefDictionaryValue>&, bool*) override {
    // No new windows from a page leaf; a web panel goes to the new page itself (a sign-in it asked for)
    if (spec_.popups_here && !url.empty()) browser->GetMainFrame()->LoadURL(url);
    return true;
  }

  void OnAfterCreated(CefRefPtr<CefBrowser> browser) override {
    browser_ = browser;
    if (closing_) {  // closed (or changed) while it was being made
      // Closed on the next turn, never in here: a forced close tears the browser down at once, and CEF goes on to
      // tell it was made (NotifyBrowserCreated) on what's left, a null pointer (Dew, build 18: a garden switch woke
      // the helper with pages opened and changed or closed at once; libcef crashed in CreateInternal, twice).
      g_closing[browser->GetIdentifier()] = this;  // the helper doesn't end before it has
      CefRefPtr<Page> self = this;
      CefPostTask(TID_UI, base::BindOnce([](CefRefPtr<Page> page) { page->Close(page->remake_); }, self));
      return;
    }
    ping_ = 0;
    missed_ = 0;
    if (!beating_) {  // one heartbeat per page, kept through its remakes
      beating_ = true;
      Beat();
    }
    showing_ = false;  // the blank page it starts on is never shown (it paints white, not see-through)
    observer_ = browser->GetHost()->AddDevToolsMessageObserver(this);
    Mute();
    if (paused_) browser->GetHost()->WasHidden(true);
    pending_scripts_.clear();
    // Chromium runs new-document scripts only while its Page domain is on (as Puppeteer and Playwright turn it on)
    if (!spec_.scripts.empty()) {
      int message = browser->GetHost()->ExecuteDevToolsMethod(0, "Page.enable", nullptr);
      if (message) pending_scripts_.insert(message);
    }
    for (const std::string& code : spec_.scripts) {
      CefRefPtr<CefDictionaryValue> params = CefDictionaryValue::Create();
      params->SetString("source", code);
      int message = browser->GetHost()->ExecuteDevToolsMethod(0, "Page.addScriptToEvaluateOnNewDocument", params);
      if (message) pending_scripts_.insert(message);
    }
    if (pending_scripts_.empty()) Load();
  }

  void OnBeforeClose(CefRefPtr<CefBrowser> browser) override {
    observer_ = nullptr;
    browser_ = nullptr;
    delete block_;
    block_ = nullptr;
    CefRefPtr<Page> keep = this;
    g_closing.erase(browser->GetIdentifier());
    if (remake_) {  // made again with its new spec (a new address, new scripts, sound's road changed)
      remake_ = closing_ = false;
      Create();
    }
    MaybeQuit();
  }

  // CefLoadHandler
  void OnLoadStart(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame, TransitionType) override {
    if (!frame->IsMain()) return;
    if (spec_.url.empty() || frame->GetURL().ToString() != "about:blank") showing_ = true;
    errors_ = 0;
    told_.clear();
    Emit("{\"kind\":\"note\",\"id\":" + Quote(id_) + ",\"text\":\"\"}");  // what it said before no longer holds
  }

  void OnLoadEnd(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame, int) override {
    if (!frame->IsMain()) return;
    if (retries_) Healed("it couldn't load for a while, then did (" + std::to_string(retries_ + 1) + " tries)");
    retries_ = 0;
    PushState();
    if (paused_) Run("window.__sprigcastVisible && window.__sprigcastVisible(false)");
  }

  void OnLoadError(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame, ErrorCode code, const CefString& words,
                   const CefString&) override {
    if (!frame->IsMain() || code == ERR_ABORTED || closing_) return;
    if (!retries_)
      Log(20, "browser source " + id_ + ": page didn't load (" + words.ToString() + "); trying again on its own");
    double wait = std::min(30.0, 3.0 * (1 << std::min(retries_, 4)));
    ++retries_;
    Later(wait, [](Page* page) { page->Load(); });
  }

  // CefRequestHandler
  void OnRenderProcessTerminated(CefRefPtr<CefBrowser>, TerminationStatus status, int code,
                                 const CefString&) override {
    Log(30, "browser source " + id_ + ": page stopped (" + std::to_string(status) + ", " + std::to_string(code) +
                "), loading it again");
    Healed("its page crashed");
    Later(2.0, [](Page* page) {
      if (page->browser_) page->browser_->Reload();
    });
  }

  CefRefPtr<CefResourceRequestHandler> GetResourceRequestHandler(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame>,
                                                                 CefRefPtr<CefRequest>, bool is_navigation, bool,
                                                                 const CefString&, bool&) override {
    return this;  // a host check per request (sign-ins, videos, YouTube embeds), nothing that waits
  }

  // CefResourceRequestHandler (on Chromium's network thread): a lookup, nothing that waits but a file's first bytes
  ReturnValue OnBeforeResourceLoad(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame,
                                   CefRefPtr<CefRequest> request, CefRefPtr<CefCallback>) override {
    cef_resource_type_t type = request->GetResourceType();
    if (type == RT_MAIN_FRAME || type == RT_SUB_FRAME) {
      // YouTube's embed player says Error 153 when it's opened with no Referer (a bare youtube.com/embed/...
      // link as the page, Maple build 15): Chrome would send the page it's embedded in; we say SprigCast's site.
      if (request->GetReferrerURL().empty() && IsYouTubeEmbed(request->GetURL().ToString()))
        request->SetReferrer("https://sprigcast.slothbloom.com/", REFERRER_POLICY_DEFAULT);
      return RV_CONTINUE;
    }
    if (type != RT_MEDIA) {
      if (g_watch_sign_ins) SignIn(browser, frame, request);
      return RV_CONTINUE;
    }
    return RV_CONTINUE;  // an MP4 is answered by GetResourceHandler
  }

  CefRefPtr<CefResourceHandler> GetResourceHandler(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame>,
                                                   CefRefPtr<CefRequest> request) override {
    if (request->GetResourceType() != RT_MEDIA) return nullptr;
    std::string url = request->GetURL().ToString();
    {
      std::lock_guard<std::mutex> lock(g_videos_lock);
      if (g_videos_base.empty() || g_video_pass.count(url)) return nullptr;
    }
    std::string target = VideoRoute(url);
    if (target.empty()) return nullptr;
    // The converter's "which file?" address: the same as its video one, with /p for /v
    size_t v = target.find("/v?u=");
    if (v == std::string::npos) return nullptr;
    target.replace(v, 5, "/p?u=");
    return new VideoHandler(url, target);
  }

  void SignIn(CefRefPtr<CefBrowser> browser, CefRefPtr<CefFrame> frame, CefRefPtr<CefRequest> request) {
    std::string address = request->GetURL().ToString();
    std::string host = HostOf(address);
    if (!IsSignInHost(host)) return;
    std::string page = browser ? OriginOf(browser->GetMainFrame()->GetURL().ToString()) : "-";
    std::string referer = OriginOf(request->GetReferrerURL().ToString());
    std::string origin = OriginOf(request->GetHeaderByName("Origin").ToString());
    std::string initiator = frame ? OriginOf(frame->GetURL().ToString()) : "-";
    if (!SignInWorthWriting(page, referer + " " + origin + " " + initiator)) return;
    cef_resource_type_t type = request->GetResourceType();
    std::string kind = type == RT_XHR ? "XHR" : type == RT_SUB_RESOURCE ? "SubResource" : std::to_string(type);
    Log(20, "page sign-in request: " + request->GetMethod().ToString() + " " + host + PathOf(address) + " from " +
                page + " (Referer " + referer + ", Origin " + origin + ", initiator " + initiator + ", kind " + kind +
                ")");
  }

  // CefJSDialogHandler: no alert/confirm/prompt boxes from a page nobody is looking at
  bool OnJSDialog(CefRefPtr<CefBrowser>, const CefString&, JSDialogType, const CefString&, const CefString&,
                  CefRefPtr<CefJSDialogCallback>, bool& suppress) override {
    suppress = true;
    return false;
  }

  bool OnBeforeUnloadDialog(CefRefPtr<CefBrowser>, const CefString&, bool,
                            CefRefPtr<CefJSDialogCallback> callback) override {
    callback->Continue(true, CefString());
    return true;
  }

  // CefPermissionHandler: camera, microphone, screen, notifications... all no
  bool OnRequestMediaAccessPermission(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame>, const CefString&, uint32_t,
                                      CefRefPtr<CefMediaAccessCallback> callback) override {
    callback->Cancel();
    return true;
  }

  bool OnShowPermissionPrompt(CefRefPtr<CefBrowser>, uint64_t, const CefString&, uint32_t,
                              CefRefPtr<CefPermissionPromptCallback> callback) override {
    callback->Continue(CEF_PERMISSION_RESULT_DENY);
    return true;
  }

  // CefDevToolsMessageObserver
  void OnDevToolsMethodResult(CefRefPtr<CefBrowser>, int message, bool success, const void* result,
                              size_t size) override {
    if (message != 0 && message == ping_) {  // Beat's question came back: the page answers
      ping_ = 0;
      missed_ = 0;
      return;
    }
    if (pending_scripts_.erase(message)) {
      if (!success)
        Log(30, "browser source " + id_ + ": one of its scripts wasn't taken: " +
                    std::string(static_cast<const char*>(result), std::min<size_t>(size, 200)));
      if (pending_scripts_.empty()) Load();
      return;
    }
    auto ask = evals_.find(message);
    if (ask == evals_.end()) return;
    Emit("{\"kind\":\"result\",\"id\":" + Quote(id_) + ",\"ask\":" + std::to_string(ask->second) +
             ",\"ok\":" + (success ? "true" : "false") + "}",
         result, size);
    evals_.erase(ask);
  }

  bool to_remake_with(const Spec& spec) const { return spec.NeedsNewPage(spec_); }
  void Remake(const Spec& spec) {
    spec_ = spec;
    if (!browser_) return;  // still being made: OnAfterCreated takes the new spec
    Close(true);
  }

 private:
  // Pages that fix themselves (user 2026-12-16): every kBeatS a page on air is asked "1" through DevTools, which its
  // main thread answers; one that leaves kMissedMost questions in a row unanswered is frozen (a script stuck in a
  // loop, a hung page process) and is made again. Crashes and pages that couldn't load are handled where Chromium
  // says so; each fix is told to SprigCast ("healed") for the leaf's status and Garden check.
  static constexpr double kBeatS = 20.0;
  static constexpr int kMissedMost = 2;

  void Beat() {
    if (closing_ && !remake_) {  // closed for good: the heartbeat (and its hold on the page) ends
      beating_ = false;
      return;
    }
    CefRefPtr<Page> self = this;
    CefPostDelayedTask(TID_UI, base::BindOnce([](CefRefPtr<Page> page) { page->Beat(); }, self),
                       static_cast<int64_t>(kBeatS * 1000));
    if (!browser_ || closing_) return;
    if (paused_ || !showing_) {  // asleep or not loaded yet: nothing to judge
      ping_ = 0;
      missed_ = 0;
      return;
    }
    if (ping_ != 0 && ++missed_ >= kMissedMost) {
      Healed("it stopped responding");
      ping_ = 0;
      missed_ = 0;
      Close(true);  // made again with the same spec (OnBeforeClose)
      return;
    }
    if (ping_ != 0) return;  // still waiting on the last one
    CefRefPtr<CefDictionaryValue> params = CefDictionaryValue::Create();
    params->SetString("expression", "1");
    ping_ = browser_->GetHost()->ExecuteDevToolsMethod(0, "Runtime.evaluate", params);
  }

  void Healed(const std::string& why) {
    Log(30, "browser source " + id_ + ": SprigCast fixed it on its own: " + why);
    Emit("{\"kind\":\"healed\",\"id\":" + Quote(id_) + ",\"why\":" + Quote(why) + "}");
  }

  void Load() {
    if (!browser_ || closing_) return;
    browser_->GetMainFrame()->LoadURL(spec_.url.empty() ? "about:blank" : spec_.url);
  }

  void Mute() {
    muted_.store(spec_.mute);
    bool sound_on = spec_.to_mixer && !spec_.mute;
    if (sound_on != sound_on_ || !said_sound_) {
      said_sound_ = true;
      sound_on_ = sound_on;
      Emit("{\"kind\":\"sound_on\",\"id\":" + Quote(id_) + ",\"on\":" + (sound_on ? "true" : "false") + "}");
    }
    ChromiumMute();
  }

  // To the mixer: Chromium hands the sound here and plays none itself, and Silent drops it here (no reload). But
  // Chromium starts its capture only once the page is heard, so the first moment of each sound would play on the
  // desktop too (Dew, build 15: at each load of an "In SprigCast" page). So Chromium's own mute stays on until the
  // capture has started (Capturing). On the desktop: Silent is Chromium's own mute.
  void ChromiumMute() {
    if (browser_) browser_->GetHost()->SetAudioMuted(spec_.to_mixer ? !capturing_ : spec_.mute);
  }

  void Capturing(bool on) {
    capturing_ = on;
    ChromiumMute();
  }

  void Run(const std::string& code) {
    if (browser_) browser_->GetMainFrame()->ExecuteJavaScript(code, "", 0);
  }

  template <typename F>
  void Later(double seconds, F what) {
    if (retry_) retry_->store(false);  // one waiting at a time
    auto live = std::make_shared<std::atomic<bool>>(true);
    retry_ = live;
    CefRefPtr<Page> self = this;
    CefPostDelayedTask(TID_UI, base::BindOnce([](CefRefPtr<Page> page, std::shared_ptr<std::atomic<bool>> alive,
                                                 F act) {
                                                if (alive->load() && !page->closing_) act(page.get());
                                              },
                                              self, live, what),
                       static_cast<int64_t>(seconds * 1000));
  }

  std::string id_;
  Spec spec_;
  CefRefPtr<CefBrowser> browser_;
  CefRefPtr<CefRegistration> observer_;
  FrameBlock* block_ = nullptr;
  bool block_failed_ = false;
  cef_cursor_type_t cursor_ = CT_POINTER;
  bool showing_ = false;  // pictures are kept once the page's own address starts loading
  bool paused_ = false;
  std::atomic<bool> closing_{false};
  bool remake_ = false;
  bool sound_on_ = false, said_sound_ = false;
  bool capturing_ = false;  // Chromium is handing this page's sound here (OnAudioStreamStarted until Stopped)
  std::atomic<bool> muted_{false};
  std::atomic<int> channels_{2};
  std::string sound_header_ = "{\"kind\":\"sound\",\"id\":" + Quote(id_) + "}";
  std::set<int> pending_scripts_;
  std::map<int, int> evals_;  // DevTools message id -> SprigCast's ask number
  int retries_ = 0;
  int ping_ = 0;    // Beat's DevTools question waiting for its answer (0: none)
  int missed_ = 0;  // Beat's questions in a row left unanswered
  bool beating_ = false;
  int errors_ = 0;
  double last_error_ = 0;
  std::set<std::string> told_;
  std::shared_ptr<std::atomic<bool>> retry_;

  IMPLEMENT_REFCOUNTING(Page);
};

void MaybeQuit() {
  if (g_quitting && g_pages.empty() && g_closing.empty()) CefQuitMessageLoop();
}

void Quit(const std::string& why) {
  if (g_quitting) return;
  g_quitting = true;
  Log(20, "page helper: ending (" + why + ")");
  auto pages = g_pages;
  g_pages.clear();
  for (auto& [id, page] : pages) page->Close();
  MaybeQuit();
  CefPostDelayedTask(TID_UI, base::BindOnce([] { CefQuitMessageLoop(); }), 3000);  // a page that won't close
}

// ---- What SprigCast asks ----------------------------------------------------------------------------------------

void Handle(std::string line) {
  CEF_REQUIRE_UI_THREAD();
  CefRefPtr<CefValue> value = CefParseJSON(line, JSON_PARSER_RFC);
  if (!value || value->GetType() != VTYPE_DICTIONARY) return;
  CefRefPtr<CefDictionaryValue> message = value->GetDictionary();
  std::string op = message->GetString("op").ToString();
  std::string id = message->GetString("id").ToString();
  if (op == "quit") {
    std::string why = message->GetString("why").ToString();
    Quit(why.empty() ? "SprigCast asked" : why);
    return;
  }
  if (g_quitting) return;
  auto it = g_pages.find(id);
  CefRefPtr<Page> page = it == g_pages.end() ? nullptr : it->second;
  if (op == "open") {
    Spec spec = Spec::From(message->GetType("page") == VTYPE_DICTIONARY ? message->GetDictionary("page") : nullptr);
    if (!page) {
      page = new Page(id, spec);
      g_pages[id] = page;
      page->Create();
    } else if (page->to_remake_with(spec)) {
      page->Remake(spec);
    } else {
      page->Apply(spec);
    }
  } else if (op == "close") {
    if (page) {
      g_pages.erase(id);
      page->Close();
    }
  } else if (op == "pause") {
    if (page) page->Pause(message->GetType("paused") == VTYPE_BOOL && message->GetBool("paused"));
  } else if (op == "reload") {
    if (page) page->Reload();
  } else if (op == "state") {
    g_state = message->GetType("state") == VTYPE_DICTIONARY ? message->GetDictionary("state")->Copy(false) : nullptr;
    for (auto& [_, each] : g_pages) each->PushState();
  } else if (op == "input") {
    if (page) page->Input(message);
  } else if (op == "local_ips") {
    // Pages at these addresses see this computer's home-network address in calls (the Guest link's host page,
    // so a guest on the same Wi-Fi connects straight across it); every other page keeps it hidden.
    CefRefPtr<CefListValue> urls = message->GetType("urls") == VTYPE_LIST ? message->GetList("urls")->Copy()
                                                                         : CefListValue::Create();
    CefRefPtr<CefValue> allowed = CefValue::Create();
    allowed->SetList(urls);
    CefString error;
    if (!CefRequestContext::GetGlobalContext()->SetPreference("webrtc.local_ips_allowed_urls", allowed, error))
      Log(20, "guest link: its page can't share this PC's home address (" + error.ToString() + ")");
  } else if (op == "videos") {
    std::lock_guard<std::mutex> lock(g_videos_lock);
    g_videos_port = message->GetType("port") == VTYPE_INT ? message->GetInt("port") : 0;
    std::string secret = message->GetString("secret").ToString();
    g_videos_base = g_videos_port && !secret.empty()
                        ? "http://127.0.0.1:" + std::to_string(g_videos_port) + "/" + secret + "/v?u="
                        : std::string();
  } else if (op == "eval") {
    int ask = message->GetType("ask") == VTYPE_INT ? message->GetInt("ask") : 0;
    if (page) {
      page->Eval(ask, message->GetString("code").ToString());
    } else {
      Emit("{\"kind\":\"result\",\"id\":" + Quote(id) + ",\"ask\":" + std::to_string(ask) + ",\"ok\":false}");
    }
  }
  // "memory" (pictures on the card) and "interact" (a window to click in) come with later steps.
}

void Listen() {
  std::string buffered;
  char chunk[65536];
  for (;;) {
#if defined(_WIN32)
    DWORD got = 0;
    if (!ReadFile(GetStdHandle(STD_INPUT_HANDLE), chunk, sizeof chunk, &got, nullptr) || !got) break;
#else
    ssize_t got = read(0, chunk, sizeof chunk);
    if (got <= 0) break;
#endif
    buffered.append(chunk, static_cast<size_t>(got));
    size_t at;
    while ((at = buffered.find('\n')) != std::string::npos) {
      std::string line = buffered.substr(0, at);
      buffered.erase(0, at + 1);
      if (!line.empty()) CefPostTask(TID_UI, base::BindOnce(&Handle, std::move(line)));
    }
  }
  // SprigCast closed: the pages go with it
  CefPostTask(TID_UI, base::BindOnce(&Handle, std::string("{\"op\":\"quit\",\"why\":\"SprigCast's pipe closed\"}")));
}

// ---- Chromium's start ------------------------------------------------------------------------------------------

class App : public CefApp, public CefBrowserProcessHandler {
 public:
  CefRefPtr<CefBrowserProcessHandler> GetBrowserProcessHandler() override { return this; }

  void OnBeforeCommandLineProcessing(const CefString& process_type, CefRefPtr<CefCommandLine> line) override {
    if (!process_type.empty()) return;
    // Sound plays without a click, in frames too (StreamBridge's Sounds page plays from iframes).
    if (!line->HasSwitch("autoplay-policy")) line->AppendSwitchWithValue("autoplay-policy", "no-user-gesture-required");
    // One crashing page can't take every page down, and five sites don't cost five page processes.
    if (!line->HasSwitch("renderer-process-limit")) line->AppendSwitchWithValue("renderer-process-limit", "2");
    // Errors only in chromium.log, in every process: Chromium's VLOG lines (file loads, capture, DNS, TLS) turned
    // on mid-run, one process after another, and filled it with this PC's paths and home-network addresses (Dew,
    // build 20 stream: 6,299 lines, "VERBOSE1" though the log asks for errors). A vmodule rule for every file sets
    // their level itself, whatever the minimum log level becomes; Chromium hands it to each child process.
    if (!line->HasSwitch("vmodule") && !line->HasSwitch("v")) line->AppendSwitchWithValue("vmodule", "*=0");
    // page_rest's sizes, to the byte and fresh.
    if (!line->HasSwitch("enable-precise-memory-info")) line->AppendSwitch("enable-precise-memory-info");
#if defined(_WIN32)
    // The network service's own sandbox (an LPAC one) needs every file of SprigCast readable by "ALL RESTRICTED
    // APPLICATION PACKAGES", which an install folder doesn't give: it stays out; pages, graphics and the rest
    // are sandboxed.
    std::string off = line->GetSwitchValue("disable-features").ToString();
    line->AppendSwitchWithValue("disable-features", off.empty() ? "NetworkServiceSandbox"
                                                                : off + ",NetworkServiceSandbox");
#endif
#if defined(__APPLE__)
    // Chromium's audio service quits about a minute after the last page sound and starts as a new program with
    // the next one; each new program makes the Mac desktop sound tap restart to leave it out. Keep it for a day.
    if (!line->HasSwitch("audio-service-quit-timeout-ms"))
      line->AppendSwitchWithValue("audio-service-quit-timeout-ms", "86400000");
#endif
  }

  IMPLEMENT_REFCOUNTING(App);
};

std::string CacheFolder(CefRefPtr<CefCommandLine> line) {
  std::string chosen = line->GetSwitchValue("sprigcast-cache").ToString();
  if (!chosen.empty()) return chosen;
#if defined(_WIN32)
  char base[MAX_PATH * 2];
  DWORD n = GetEnvironmentVariableA("LOCALAPPDATA", base, sizeof base);
  if (n && n < sizeof base) return std::string(base) + "\\Slothbloom\\SprigCast\\pages";
#elif defined(__APPLE__)
  if (const char* home = std::getenv("HOME"))
    return std::string(home) + "/Library/Application Support/Slothbloom/SprigCast/pages";
#else
  if (const char* home = std::getenv("HOME")) return std::string(home) + "/.cache/Slothbloom/SprigCast/pages";
#endif
  return std::string();
}

#if defined(__linux__)
std::string ReadSmall(const char* path) {
  FILE* file = std::fopen(path, "r");
  if (!file) return {};
  char text[32] = {0};
  size_t got = std::fread(text, 1, sizeof text - 1, file);
  std::fclose(file);
  std::string out(text, got);
  while (!out.empty() && (out.back() == '\n' || out.back() == ' ')) out.pop_back();
  return out;
}

// Chromium's Linux sandbox needs either chrome-sandbox beside this program owned by root with the setuid bit (a
// package can set that; a .tar.gz or AppImage can't), or user namespaces, which Ubuntu 24.04's AppArmor keeps from
// apps without a profile. With neither, Chromium would stop at start ("No usable sandbox"): pages run without it,
// said once in the log. "" = usable, else why not.
std::string LinuxSandboxMissing() {
  char self[4096];
  ssize_t n = readlink("/proc/self/exe", self, sizeof self - 1);
  if (n > 0) {
    self[n] = 0;
    std::string helper(self);
    helper = helper.substr(0, helper.rfind('/') + 1) + "chrome-sandbox";
    struct stat info {};
    if (stat(helper.c_str(), &info) == 0 && info.st_uid == 0 && (info.st_mode & S_ISUID)) return {};
  }
  if (ReadSmall("/proc/sys/kernel/unprivileged_userns_clone") == "0") return "user namespaces are off";
  if (ReadSmall("/proc/sys/user/max_user_namespaces") == "0") return "user namespaces are off";
  if (ReadSmall("/proc/sys/kernel/apparmor_restrict_unprivileged_userns") == "1")
    return "AppArmor keeps user namespaces from apps without a profile, and chrome-sandbox isn't setuid root";
  return {};
}
#endif

int RunHelper(const CefMainArgs& args, CefRefPtr<CefCommandLine> line, void* sandbox_info) {
  CefRefPtr<App> app = new App();
  int code = CefExecuteProcess(args, app, sandbox_info);
  if (code >= 0) return code;  // one of Chromium's own processes (pages, graphics, network), not this one

  // The pipe is ours alone: anything else this process (or Chromium) prints goes to stderr.
#if defined(_WIN32)
  g_out = GetStdHandle(STD_OUTPUT_HANDLE);
  SetStdHandle(STD_OUTPUT_HANDLE, GetStdHandle(STD_ERROR_HANDLE));
#else
  g_out = dup(1);
  dup2(2, 1);
#endif

  CefSettings settings;
  // Chromium's sandbox keeps a page's process from the rest of the PC (user 2026-12-16 "turn it on"): Windows
  // (CEF's bootstrap), Mac (each helper app starts its sandbox) and Linux where the system lets it. --no-sandbox
  // (SprigCast passes it after the helper stopped at start again and again) turns it off.
  settings.no_sandbox = line->HasSwitch("no-sandbox");
#if defined(_WIN32)
  if (!sandbox_info) settings.no_sandbox = true;
#elif defined(__linux__)
  if (!settings.no_sandbox) {
    std::string missing = LinuxSandboxMissing();
    if (!missing.empty()) {
      settings.no_sandbox = true;
      Log(30, "page helper: Chromium's sandbox isn't available here (" + missing + "): pages run without it");
    }
  }
#endif
  settings.windowless_rendering_enabled = true;
  settings.multi_threaded_message_loop = false;
  settings.persist_session_cookies = true;
  settings.background_color = 0;
  settings.log_severity = LOGSEVERITY_ERROR;
  CefString(&settings.accept_language_list) = "en-US,en";  // what an English Chrome asks pages for
  std::string cache = CacheFolder(line);
  if (!cache.empty()) {
    CefString(&settings.root_cache_path) = cache;
    CefString(&settings.cache_path) = cache;
#if defined(_WIN32)
    CefString(&settings.log_file) = cache + "\\chromium.log";
#else
    CefString(&settings.log_file) = cache + "/chromium.log";
#endif
  }
#if defined(__APPLE__)
  if (!g_mac_bundle.empty()) {
    CefString(&settings.main_bundle_path) = g_mac_bundle;
    CefString(&settings.framework_dir_path) =
        g_mac_bundle + "/Contents/Frameworks/Chromium Embedded Framework.framework";
  }
#endif
  if (!CefInitialize(args, settings, app, sandbox_info)) {
    Log(40, "page helper: Chromium didn't start (code " + std::to_string(CefGetExitCode()) + ")");
    return 1;
  }
  Log(20, "page helper: CEF " + std::string(CEF_VERSION) + " (Chromium " + std::to_string(CHROME_VERSION_MAJOR) +
              ") ready" + (settings.no_sandbox ? ", without Chromium's sandbox" : ", sandboxed"));
  std::thread(Listen).detach();
  CefRunMessageLoop();
  g_pages.clear();
  g_closing.clear();
  g_state = nullptr;
  CefShutdown();
  return 0;
}

}  // namespace

// The Mac's main (src/main_mac.mm) sets up Cocoa first, then comes here.
std::string g_mac_bundle;
int SprigCastPagesRun(const CefMainArgs& args, CefRefPtr<CefCommandLine> line) {
  return RunHelper(args, line, nullptr);
}

#if defined(_WIN32) && defined(CEF_USE_BOOTSTRAP)
// Windows with the sandbox: CEF's bootstrap.exe (shipped as SprigCastPages.exe) starts the sandbox, loads this
// program (SprigCastPages.dll) and comes here, in every one of Chromium's processes.
CEF_BOOTSTRAP_EXPORT int RunWinMain(HINSTANCE instance, LPWSTR, int, void* sandbox_info, cef_version_info_t*) {
  CefMainArgs args(instance);
  CefRefPtr<CefCommandLine> line = CefCommandLine::CreateCommandLine();
  line->InitFromString(::GetCommandLineW());
  return RunHelper(args, line, sandbox_info);
}
#elif defined(_WIN32)
int APIENTRY wWinMain(HINSTANCE instance, HINSTANCE, LPWSTR, int) {
  CefMainArgs args(instance);
  CefRefPtr<CefCommandLine> line = CefCommandLine::CreateCommandLine();
  line->InitFromString(::GetCommandLineW());
  return RunHelper(args, line, nullptr);
}
#elif !defined(__APPLE__)
int main(int argc, char* argv[]) {
  CefMainArgs args(argc, argv);
  CefRefPtr<CefCommandLine> line = CefCommandLine::CreateCommandLine();
  line->InitFromArgv(argc, argv);
  return RunHelper(args, line, nullptr);
}
#endif
