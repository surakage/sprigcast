// Shared by engine.cpp and gl_engine.cpp: the parts of a frame (draw_frame) that are the same on every system.
// Included once by each, inside its unnamed namespace, after its steps (at, at_source, check) and its
// take_video_picture and just before its draw_frame.
#pragma once

// Videos, GIFs, sound files and audio visualizers: each one's newest picture.
void take_videos(sc_engine &e, const std::vector<std::pair<uint64_t, std::shared_ptr<void>>> &medias,
                 const std::vector<std::pair<uint64_t, std::shared_ptr<void>>> &visuals,
                 const std::unordered_map<uint64_t, std::pair<int, int>> &media_sizes,
                 const std::shared_ptr<const SnapData> &snapshot, int64_t now, std::unordered_set<uint64_t> &changed) {
    // Videos, GIFs and sound files the engine plays: the picture due now, straight from the player.
    for (auto found = e.media_seen.begin(); found != e.media_seen.end();) {
        auto same = [&](const auto &m) { return m.first == found->first; };
        const bool here = std::any_of(medias.begin(), medias.end(), same) ||
                          std::any_of(visuals.begin(), visuals.end(), same);
        found = here ? std::next(found) : e.media_seen.erase(found);
    }
    for (auto found = e.media_sized.begin(); found != e.media_sized.end();) {
        const auto same = [&](const auto &m) { return m.first == found->first; };
        found = std::any_of(medias.begin(), medias.end(), same) ? std::next(found) : e.media_sized.erase(found);
    }
    for (auto found = e.turns.begin(); found != e.turns.end();) {
        const auto same = [&](const auto &m) { return m.first == found->first; };
        found = std::any_of(medias.begin(), medias.end(), same) ? std::next(found) : e.turns.erase(found);
    }
    for (auto found = e.turn_draws.begin(); found != e.turn_draws.end();) {
        const auto same = [&](const auto &m) { return m.first == found->first; };
        if (std::any_of(medias.begin(), medias.end(), same)) {
            ++found;
            continue;
        }
        if (found->second.raw) check(sc_source_forget(e.dev, sc::turn_raw_id(found->first)));
        found = e.turn_draws.erase(found);
    }
    for (auto &[id, player] : medias) {
        auto &seen = e.media_seen[id];
        if (seen.first != player.get()) seen = {player.get(), 0};
        const auto sized = media_sizes.find(id);
        const std::pair<int, int> size = sized == media_sizes.end() ? std::pair<int, int>{0, 0} : sized->second;
        auto &has = e.media_sized[id];
        if (has != size) {  // a new size: the picture it has is taken again, laid out at it
            has = size;
            seen.second = 0;
        }
        MediaDue due;
        at_source(e, "asking a video for its picture", id);
        media_due(player, &seen.second, &due);
        const int own_w = due.how.layout_width, own_h = due.how.layout_height;  // the picture as it comes
        if (due.what == SC_MEDIA_PICTURE && size.first > 0 && size.second > 0) {
            due.how.layout_width = size.first;
            due.how.layout_height = size.second;
        }
        if (due.what == SC_MEDIA_PICTURE && e.turn_hold_on) {  // turned before its leaf: the old picture a moment
            const auto &snap = snapshot ? snapshot : e.kept_snapshot;
            const int box = snap ? sc::turn_box_shape(snap->items, id, size) : -2;
            sc::TurnHold &turn = e.turns[id];
            const double now_s = static_cast<double>(now) / static_cast<double>(qpf());
            const bool was = turn.until >= 0;
            const double began = was ? turn.until - sc::TURN_HOLD_S : now_s;
            // Its shape as it shows: a phone on its side (phone_turn.h) is drawn turned.
            const int shown_w = own_w > 0 ? own_w : due.how.width, shown_h = own_h > 0 ? own_h : due.how.height;
            const bool hold = due.turn & 1 ? turn.feed(shown_h, shown_w, box, now_s)
                                           : turn.feed(shown_w, shown_h, box, now_s);
            if (was && !hold)
                log_line(SC_LOG_INFO, "engine: a turned video's last picture stayed " +
                                          std::to_string(static_cast<int>(1000 * (now_s - began))) +
                                          " ms, until " +
                                          (box == turn.shape                ? "its leaf turned too"
                                           : now_s - began >= sc::TURN_HOLD_S ? "the most it waits (1 s)"
                                                                              : "its leaf stopped needing it"));
            if (hold) {
                seen.second = 0;  // the newest picture is asked for again next frame
                continue;
            }
        }
        // A phone on its side (phone_turn.h): its picture goes to a hidden source, and its own source is drawn from
        // that, turned (easing round for a moment after each turn).
        sc::TurnDraw &turned = e.turn_draws[id];
        const double turn_now = static_cast<double>(now) / static_cast<double>(qpf());
        if (due.what == SC_MEDIA_PICTURE) turned.take(due.turn, turn_now, true);
        const bool to_raw = due.what == SC_MEDIA_PICTURE && (turned.turns != 0 || turned.spinning(turn_now));
        const uint64_t to = to_raw ? sc::turn_raw_id(id) : id;
        if (to_raw) {
            turned.pic_w = own_w > 0 ? own_w : due.how.width;
            turned.pic_h = own_h > 0 ? own_h : due.how.height;
            const bool odd = turned.turns & 1;
            turned.box_w = size.first > 0 && size.second > 0 ? size.first : odd ? turned.pic_h : turned.pic_w;
            turned.box_h = size.first > 0 && size.second > 0 ? size.second : odd ? turned.pic_w : turned.pic_h;
            due.how.layout_width = turned.pic_w;  // the hidden picture is laid out as it comes
            due.how.layout_height = turned.pic_h;
        }
        const bool picture = due.what == SC_MEDIA_PICTURE && (due.data || due.texture);
        if (picture || due.what == SC_MEDIA_BLANK) changed.insert(id);
        if (picture) {
            e.kept_sources.erase(id);
            take_video_picture(e, id, to, due);
        } else if (due.what == SC_MEDIA_BLANK) {
            static const uint8_t nothing[16] = {};
            sc_upload how{};
            how.format = SC_FMT_RGBA;
            how.width = how.height = 2;
            how.stride = 8;
            e.kept_sources.erase(id);
            check(sc_source_upload(e.dev, id, nothing, &how));
        }
        if (to_raw || (turned.raw && turned.started >= 0)) {  // drawn turned: each new picture, and while easing
            turned.raw = true;
            const double degrees = turned.angle(turn_now);
            if (turned.started >= 0 && turn_now - turned.started >= sc::TURN_SPIN_S) turned.started = -1;
            const sc_item item = sc::turn_item(sc::turn_raw_id(id), turned.pic_w, turned.pic_h, turned.box_w,
                                               turned.box_h, degrees);
            at(e, "turning a phone's picture", id);
            check(sc_source_draws(e.dev, id, turned.box_w, turned.box_h, &item, 1));
            changed.insert(id);
            changed.insert(sc::turn_raw_id(id));  // the list's own picture is new too (compose_math.h list_cuts)
        } else if (turned.raw && due.what != SC_MEDIA_NO_PICTURE) {  // upright again: shown straight from here on
            turned.raw = false;
            check(sc_source_forget(e.dev, sc::turn_raw_id(id)));
        }
    }
    // Audio visualizers: the newest drawing, straight from the visualizer's thread.
    for (auto &[id, drawings] : visuals) {
        auto &seen = e.media_seen[id];
        if (seen.first != drawings.get()) seen = {drawings.get(), 0};
        MediaDue due;
        at_source(e, "a visualizer's drawing", id);
        visual_due(drawings, &seen.second, &due);
        if (due.what == SC_MEDIA_PICTURE && due.data) {
            changed.insert(id);
            e.kept_sources.erase(id);
            check(sc_source_upload(e.dev, id, due.data, &due.how));
        }
    }
}

// Sources that have rested long enough for their picture to leave the card (sc_engine_source_rest); their copy waits in
// e.rests. One drawn from a list lets go of the drawing, not of the pictures in it. One with no copy (a photo doesn't
// pack) keeps its picture. Under e.state.
std::vector<uint64_t> rested_long(sc_engine &e, int64_t now) {
    std::vector<uint64_t> out;
    for (auto found = e.rests.begin(); found != e.rests.end();) {
        const uint64_t id = found->first;
        Rest &rest = found->second;
        if (rest.gone || now < rest.until) {
            ++found;
            continue;
        }
        const auto kept = e.kept_sources.find(id);
        const auto list = e.kept_draws.find(id);
        const bool other = e.uploads.count(id) || e.draws.count(id) || e.medias.count(id) || e.visuals.count(id) ||
                           e.shareds.count(id);
        if (other || (list == e.kept_draws.end() && kept == e.kept_sources.end() && !rest.pic.held())) {
            found = e.rests.erase(found);
            continue;
        }
        if (list != e.kept_draws.end()) {
            rest.list = std::move(list->second);
            e.kept_draws.erase(list);
        } else if (kept != e.kept_sources.end()) {
            rest.pic = std::move(kept->second);
            e.kept_sources.erase(kept);
        }
        rest.gone = true;
        out.push_back(id);
        ++found;
    }
    return out;
}

// Pictures and drawing lists from Python, marquees that slid on, and new looks and masks. `used` gets the pictures'
// memory back, for Python's next ones.
void take_pictures(sc_engine &e, std::unordered_map<uint64_t, Pic> &uploads,
                   std::unordered_map<uint64_t, DrawList> &draws,
                   std::unordered_map<uint64_t, LookData> &looks, std::unordered_map<uint64_t, MaskData> &masks,
                   int64_t now, std::unordered_set<uint64_t> &changed,
                   std::vector<std::pair<uint64_t, Pic>> &used) {
    for (auto &[id, pic] : uploads) {
        at_source(e, "uploading a picture from Python", id);
        check(sc_source_upload(e.dev, id, pic.data.data(), &pic.how));
        changed.insert(id);
        e.kept_draws.erase(id);
        if (pic.keep) {
            if (!pic.packed.empty()) std::vector<uint8_t>().swap(pic.data);
            e.kept_sources[id] = std::move(pic);
        } else {
            e.kept_sources.erase(id);
            used.emplace_back(id, std::move(pic));
        }
    }
    // Sources drawn from a list (after the pictures above, which the lists use).
    static const bool on_clock = sc::env_says_off("SPRIGCAST_TICKER_ON_CLOCK");
    const double ticks_s = static_cast<double>(qpf()), slide_clock = e.slide.step(
        static_cast<double>(e.frame_due_at) / ticks_s, static_cast<double>(e.frame_every) / ticks_s);
    const double list_clock = on_clock ? static_cast<double>(now) / ticks_s : slide_clock;  // (Python's perf_counter())
    for (auto &[id, d] : draws) {
        at_source(e, "drawing a source's list", id);
        check(draw_list_now(e.dev, id, d, list_clock));
        changed.insert(id);
        if (d.count < 0) {
            e.kept_draws.erase(id);
        } else {
            e.kept_sources.erase(id);
            e.kept_draws[id] = std::move(d);
        }
    }
    // Marquees slide on their own (Ticker's words): drawn again once they have moved half a pixel, and only then,
    // so a slow one doesn't redraw its canvas every frame. Lazily: the list is drawn for the next canvas needing it.
    for (auto &[id, d] : e.kept_draws) {
        if (!d.moving || d.count < 0) continue;
        double moved = std::fabs(sc::marquee_shift(d.marquee, list_clock) - d.shift_drawn);
        if (d.marquee.period > 0.0f) moved = std::min(moved, static_cast<double>(d.marquee.period) - moved);
        if (!std::isnan(d.shift_drawn) && moved < sc::MARQUEE_STEP_PX) continue;
        at_source(e, "sliding a source's list", id);
        e.late_steps.words_slide();
        check(draw_list_now(e.dev, id, d, list_clock));
        changed.insert(id);
    }
    // Lists showing a camera's own eyes and mouth, or hiding the person on it (sc_source_draws_faces): drawn again
    // with each new picture of that camera.
    for (auto &[id, d] : e.kept_draws) {
        if (d.faces.empty() || d.count < 0 || changed.count(id)) continue;
        const bool due = std::any_of(d.faces.begin(), d.faces.end(), [&](const sc_face_draw &f) {
            return sc::face::follows_camera(f) && changed.count(f.camera);
        });
        if (!due) continue;
        at_source(e, "drawing a face from its camera", id);
        check(draw_list_now(e.dev, id, d, list_clock));
        changed.insert(id);
    }
    for (auto &[id, look] : looks) {
        check(sc_look_set(e.dev, id, look.table.data(), look.n));
        e.kept_looks[id] = std::move(look);
    }
    for (auto &[id, m] : masks) {
        check(sc_mask_set(e.dev, id, m.rgba.data(), m.width, m.height, m.luma ? 1 : 0));
        e.kept_masks[id] = std::move(m);
    }
}

// A new snapshot of the blooms, then the still copies of frozen items.
void set_blooms_and_holds(sc_engine &e, const std::shared_ptr<const SnapData> &snapshot,
                          const std::vector<std::pair<uint64_t, HoldWant>> &holds, double seconds,
                          std::unordered_set<uint64_t> &changed) {
    if (snapshot) {
        sc_snapshot v = view_of(*snapshot);
        check(sc_snapshot_set(e.dev, &v));
        e.kept_snapshot = snapshot;
    }

    // Still copies for items frozen on their own: made once, from the pictures as they are this frame, before any
    // canvas is drawn. One with nothing to copy yet is tried again next frame; one that fails isn't tried again.
    for (auto made = e.holds_made.begin(); made != e.holds_made.end();) {
        const bool wanted = std::any_of(holds.begin(), holds.end(),
                                        [&](const auto &h) { return h.first == made->first; });
        made = wanted ? std::next(made) : e.holds_made.erase(made);
    }
    for (const auto &[id, want] : holds) {
        auto made = e.holds_made.find(id);
        if (made != e.holds_made.end() && made->second == want.serial) continue;
        at_source(e, "copying a frozen item's picture", id);
        const int code = sc_source_hold(e.dev, id, want.source, want.scene, seconds);
        if (code == SC_NOT_YET) continue;
        check(code);
        changed.insert(id);
        e.holds_made[id] = want.serial;
    }
}

void start_transition(RunningTransition &run, const TransitionCfg &want, double seconds) {
    if (want.serial != run.serial) {  // a new one (or a stop) from Python: it starts this frame
        run.serial = want.serial;
        run.from = want.from;
        run.how = want.how;
        run.move = want.move;
        run.start = seconds;
        run.on = run.from != 0;
    }
}

// The canvas, part way through its transition or its bloom alone. False while the transition runs: its picture never
// stands for the next frame.
bool draw_canvas(sc_canvas *c, RunningTransition &run, uint64_t scene, double seconds) {
    if (run.on) {
        const double progress = (seconds - run.start) / std::max(0.001, static_cast<double>(run.how.seconds));
        if (progress < 1.0 && run.how.mode == SC_TRANSITION_MOVE) {
            if (run.move) {
                check(render_move_on(c, run.from, scene, *run.move, seconds, static_cast<float>(progress)));
                return false;
            }
        } else if (progress < 1.0) {
            // Easing (Fade, Slide, Swipe, Wipe, Leaf, Bloom; not a stinger, timed by its clip): the same curves
            // as the Move's. A spring's overshoot is held at the end by the shader (it clamps 0 .. 1).
            const int easing = run.how.mode == SC_TRANSITION_STINGER ? 0 : run.how.easing;
            const double eased = easing > 0 ? sc::move_ease(easing - 1, progress) : progress;
            check(sc_canvas_render_transition(c, run.from, scene, seconds, &run.how,
                                              static_cast<float>(eased)));
            return false;
        }
        run.on = false;
    }
    if (scene) check(sc_canvas_render(c, scene, seconds));
    else check(sc_canvas_clear(c, 0, 0, 0, 0));
    return true;
}
