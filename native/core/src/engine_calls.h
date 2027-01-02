// Shared by engine.cpp and gl_engine.cpp: the sc_engine_* calls that are the same on every system (they only hand
// work to the frame thread). Included once by each, inside extern "C" and after its helpers.
#pragma once

SC_API int sc_engine_set_rate(sc_engine *engine, int fps_num, int fps_den) {
    return engine_call(engine, "sc_engine_set_rate", [&]() -> int {
        if (fps_num < 1 || fps_den < 1 || fps_num > 240 * fps_den || fps_num < fps_den)
            return fail(SC_ERR_ARGUMENT, "sc_engine_set_rate: 1 to 240 frames a second");
        {
            std::lock_guard<std::mutex> lock(engine->state);
            engine->rate_num = fps_num;
            engine->rate_den = fps_den;
            engine->rate_changed = true;
        }
        wake(engine);
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_set(sc_engine *engine, int index, int width, int height) {
    return engine_call(engine, "sc_engine_canvas_set", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES) return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_set: no such slot");
        const bool off = width == 0 && height == 0;
        if (!off && (width < 1 || height < 1 || width > 16384 || height > 16384))
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_set: size must be 1 to 16384 each way");
        {
            std::lock_guard<std::mutex> lock(engine->state);
            engine->canvases[index].width = width;
            engine->canvases[index].height = height;
            if (off) engine->canvases[index].scene = 0;
        }
        wake(engine);
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_show(sc_engine *engine, int index, uint64_t scene) {
    return engine_call(engine, "sc_engine_canvas_show", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES) return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_show: no such slot");
        std::lock_guard<std::mutex> lock(engine->state);
        engine->canvases[index].scene = scene;
        return SC_OK;
    });
}

SC_API int sc_engine_source_hold(sc_engine *engine, uint64_t id, uint64_t source, uint64_t scene) {
    return engine_call(engine, "sc_engine_source_hold", [&]() -> int {
        if (!id || (source != 0) == (scene != 0) || id == source)
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_hold: no id, or not exactly one of a source and a scene");
        std::lock_guard<std::mutex> lock(engine->state);
        engine->holds[id] = HoldWant{source, scene, ++engine->hold_serial};
        engine->forgets.erase(id);
        return SC_OK;
    });
}

SC_API int sc_engine_source_rest(sc_engine *engine, uint64_t id, double after_s) {
    return engine_call(engine, "sc_engine_source_rest", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_rest: no id");
        if (after_s >= 0) {
            Pic last;
            {
                std::lock_guard<std::mutex> lock(engine->state);
                if (engine->rests.count(id)) return SC_OK;
                auto found = engine->spare.find(id);
                if (found != engine->spare.end()) {
                    last = std::move(found->second);
                    engine->spare.erase(found);
                }
            }
            if (last.how.width > 0 && last.data.size()) sc::still_pack(last.data.data(), last.data.size(), last.packed);
            std::vector<uint8_t>().swap(last.data);
            last.keep = true;
            const double wait = std::min(after_s, 86400.0) * static_cast<double>(qpf());
            std::lock_guard<std::mutex> lock(engine->state);
            Rest &rest = engine->rests[id];
            rest.until = qpc() + static_cast<int64_t>(wait);
            rest.pic = std::move(last);
            return SC_OK;
        }
        Rest rest;
        {
            std::lock_guard<std::mutex> lock(engine->state);
            auto found = engine->rests.find(id);
            if (found == engine->rests.end()) return SC_OK;
            rest = std::move(found->second);
            engine->rests.erase(found);
        }
        if (!rest.gone) return SC_OK;  // its picture never left
        if (!rest.pic.packed.empty()) sc::still_unpack(rest.pic.packed, rest.pic.data);  // (not on the frame thread)
        rest.pic.keep = true;
        std::lock_guard<std::mutex> lock(engine->state);
        if (engine->uploads.count(id) || engine->draws.count(id) || engine->forgets.count(id)) return SC_OK;
        if (rest.list.count >= 0) engine->draws[id] = std::move(rest.list);
        else engine->uploads[id] = std::move(rest.pic);
        return SC_OK;
    });
}

SC_API int sc_engine_source_media_size(sc_engine *engine, uint64_t id, int width, int height) {
    return engine_call(engine, "sc_engine_source_media_size", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_media_size: no id");
        std::lock_guard<std::mutex> lock(engine->state);
        if (width > 0 && height > 0) engine->media_sizes[id] = {width, height};
        else engine->media_sizes.erase(id);
        return SC_OK;
    });
}

SC_API int sc_engine_source_behind(sc_engine *engine, uint64_t id, double seconds) {
    return engine_call(engine, "sc_engine_source_behind", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_behind: no id");
        if (!sc::face::behind_allowed()) return SC_OK;
        std::lock_guard<std::mutex> lock(engine->state);
        if (seconds > 0)
            engine->behind_asks[id] = {std::min(seconds, sc::face::BEHIND_MOST_S),
                                       sc::face::now_seconds() + sc::face::BEHIND_ASK_S};
        else engine->behind_asks.erase(id);
        return SC_OK;
    });
}

SC_API int sc_face_draw_kinds(void) { return SC_FACE_WARP; }

SC_API int sc_engine_source_draws(sc_engine *engine, uint64_t id, int width, int height, const sc_item *items,
                                  int count) {
    return sc_engine_source_draws_faces(engine, id, width, height, items, count, nullptr, 0);
}

SC_API int sc_engine_source_draws_faces(sc_engine *engine, uint64_t id, int width, int height, const sc_item *items,
                                        int count, const sc_face_draw *faces, int face_count) {
    return engine_call(engine, "sc_engine_source_draws", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_draws: no id");
        if (count > 4096 || (count > 0 && !items) || width > 8192 || height > 8192)
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_draws: too big, or no items");
        if (face_count < 0 || face_count > 64 || (face_count > 0 && !faces))
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_draws: too many faces, or none");
        DrawList d;
        d.width = width;
        d.height = height;
        d.count = width > 0 && height > 0 ? count : -1;
        if (d.count > 0) d.items.assign(items, items + count);
        if (d.count >= 0) d.faces.assign(faces, faces + face_count);
        std::lock_guard<std::mutex> lock(engine->state);
        engine->uploads.erase(id);  // the list is newer than a picture sent before it
        engine->rests.erase(id);
        engine->forgets.erase(id);
        engine->draws[id] = std::move(d);
        return SC_OK;
    });
}

SC_API int sc_engine_source_marquee(sc_engine *engine, uint64_t id, int width, int height, const sc_item *items,
                                    const float *widths, int count, int moving_from, float px_per_s, float clip_x0,
                                    float clip_x1, float period, double t0) {
    return engine_call(engine, "sc_engine_source_marquee", [&]() -> int {
        if (!id) return fail(SC_ERR_ARGUMENT, "sc_engine_source_marquee: no id");
        if (count > 4096 || (count > 0 && (!items || !widths)) || width > 8192 || height > 8192)
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_marquee: too big, or no items");
        if (moving_from < 0 || moving_from > std::max(0, count) || !std::isfinite(px_per_s) ||
            !std::isfinite(clip_x0) || !std::isfinite(clip_x1) || !std::isfinite(period) || period < 0.0f ||
            !std::isfinite(t0))
            return fail(SC_ERR_ARGUMENT, "sc_engine_source_marquee: bad slide");
        DrawList d;
        d.width = width;
        d.height = height;
        d.count = width > 0 && height > 0 ? count : -1;
        if (d.count > 0) {
            d.items.assign(items, items + count);
            d.moving = true;
            d.marquee.moving_from = moving_from;
            d.marquee.px_per_s = px_per_s;
            d.marquee.clip_x0 = clip_x0;
            d.marquee.clip_x1 = clip_x1;
            d.marquee.period = period;
            d.marquee.t0 = t0;
            d.marquee.widths.assign(widths, widths + count);
        }
        std::lock_guard<std::mutex> lock(engine->state);
        engine->uploads.erase(id);  // the list is newer than a picture sent before it
        engine->rests.erase(id);
        engine->forgets.erase(id);
        engine->draws[id] = std::move(d);
        return SC_OK;
    });
}

SC_API int sc_engine_look_set(sc_engine *engine, uint64_t id, const float *table, int n) {
    return engine_call(engine, "sc_engine_look_set", [&]() -> int {
        if (!table || !id || n < 2 || n > 256) return fail(SC_ERR_ARGUMENT, "sc_engine_look_set: bad look");
        LookData look;
        look.n = n;
        look.table.assign(table, table + static_cast<size_t>(n) * n * n * 3);
        std::lock_guard<std::mutex> lock(engine->state);
        engine->looks[id] = std::move(look);
        return SC_OK;
    });
}

SC_API int sc_engine_mask_set(sc_engine *engine, uint64_t id, const uint8_t *rgba, int width, int height, int luma) {
    return engine_call(engine, "sc_engine_mask_set", [&]() -> int {
        if (!rgba || !id || width < 1 || height < 1 || width > 4096 || height > 4096)
            return fail(SC_ERR_ARGUMENT, "sc_engine_mask_set: bad picture");
        MaskData m;
        m.width = width;
        m.height = height;
        m.luma = luma != 0;
        m.rgba.assign(rgba, rgba + static_cast<size_t>(width) * height * 4);
        std::lock_guard<std::mutex> lock(engine->state);
        engine->masks[id] = std::move(m);
        return SC_OK;
    });
}

SC_API int sc_engine_snapshot_set(sc_engine *engine, const sc_snapshot *snapshot) {
    return engine_call(engine, "sc_engine_snapshot_set", [&]() -> int {
        if (!snapshot || snapshot->scene_count < 0 || snapshot->item_count < 0 || snapshot->effects_count < 0 ||
            (snapshot->scene_count && !snapshot->scenes) || (snapshot->item_count && !snapshot->items) ||
            (snapshot->effects_count && !snapshot->effects))
            return fail(SC_ERR_ARGUMENT, "sc_engine_snapshot_set: bad snapshot");
        auto snap = std::make_shared<SnapData>();
        snap->scenes.assign(snapshot->scenes, snapshot->scenes + snapshot->scene_count);
        snap->items.assign(snapshot->items, snapshot->items + snapshot->item_count);
        snap->effects.assign(snapshot->effects, snapshot->effects + snapshot->effects_count);
        for (const sc_scene &scene : snap->scenes) {
            if (scene.first_item < 0 || scene.item_count < 0 ||
                static_cast<int64_t>(scene.first_item) + scene.item_count > snapshot->item_count)
                return fail(SC_ERR_ARGUMENT, "sc_engine_snapshot_set: a scene's items are outside the item list");
        }
        std::lock_guard<std::mutex> lock(engine->state);
        engine->snapshot = std::move(snap);
        engine->snapshot_new = true;
        return SC_OK;
    });
}

SC_API int sc_engine_stats_get(sc_engine *engine, sc_engine_stats *out) {
    return guarded("sc_engine_stats_get", [&]() -> int {
        if (!engine || !out) return fail(SC_ERR_ARGUMENT, "sc_engine_stats_get: no engine or output");
        std::lock_guard<std::mutex> lock(engine->state);
        *out = engine->stats;
        out->time = static_cast<double>(qpc() - engine->born) / static_cast<double>(qpf());
        out->hung = engine->hung.load() ? 1 : 0;
        out->faulted = engine->dead.load() ? 1 : 0;
        return SC_OK;
    });
}

SC_API int sc_engine_costs_take(sc_engine *engine, uint64_t *ids, float *ms, int max, int *count) {
    return guarded("sc_engine_costs_take", [&]() -> int {
        if (!engine || !count || max < 0 || (max > 0 && (!ids || !ms)))
            return fail(SC_ERR_ARGUMENT, "sc_engine_costs_take: no engine or room");
        std::vector<std::pair<uint64_t, int64_t>> all;
        {
            std::lock_guard<std::mutex> lock(engine->state);
            all.assign(engine->costs.begin(), engine->costs.end());
            engine->costs.clear();
        }
        std::sort(all.begin(), all.end(), [](const auto &a, const auto &b) { return a.second > b.second; });
        const int n = std::min(max, static_cast<int>(all.size()));
        for (int i = 0; i < n; ++i) {
            ids[i] = all[static_cast<size_t>(i)].first;
            ms[i] = static_cast<float>(1000.0 * static_cast<double>(all[static_cast<size_t>(i)].second) /
                                       static_cast<double>(qpf()));
        }
        *count = n;
        return SC_OK;
    });
}

SC_API int sc_engine_redraws_take(sc_engine *engine, uint64_t *ids, uint32_t *counts, int max, int *count) {
    return guarded("sc_engine_redraws_take", [&]() -> int {
        if (!engine || !count || max < 0 || (max > 0 && (!ids || !counts)))
            return fail(SC_ERR_ARGUMENT, "sc_engine_redraws_take: no engine or room");
        std::vector<std::pair<uint64_t, uint32_t>> all;
        {
            std::lock_guard<std::mutex> lock(engine->state);
            all.assign(engine->redrawn_by.begin(), engine->redrawn_by.end());
            engine->redrawn_by.clear();
        }
        std::sort(all.begin(), all.end(), [](const auto &a, const auto &b) { return a.second > b.second; });
        const int n = std::min(max, static_cast<int>(all.size()));
        for (int i = 0; i < n; ++i) {
            ids[i] = all[static_cast<size_t>(i)].first;
            counts[i] = all[static_cast<size_t>(i)].second;
        }
        *count = n;
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_transition(sc_engine *engine, int index, uint64_t from, const sc_transition *how) {
    return engine_call(engine, "sc_engine_canvas_transition", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES)
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_transition: no such slot");
        const bool stop = from == 0 || !how;
        const bool known = (how && how->mode >= SC_TRANSITION_FADE && how->mode <= SC_TRANSITION_BLOOM) ||
                           (how && how->mode == SC_TRANSITION_STINGER);
        if (!stop && (!known || !(how->seconds > 0)))
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_transition: unknown kind or no length");
        std::lock_guard<std::mutex> lock(engine->state);
        TransitionCfg &t = engine->transitions[index];
        t.from = stop ? 0 : from;
        t.how = stop ? sc_transition{} : *how;
        t.move.reset();
        ++t.serial;
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_move(sc_engine *engine, int index, uint64_t from, float seconds, const sc_move *move) {
    return engine_call(engine, "sc_engine_canvas_move", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES || !from || !move || !(seconds > 0))
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_move: no such slot, no scene or move, or no length");
        auto plan = std::make_shared<sc::MovePlan>();
        const char *why = nullptr;
        if (!sc::move_plan(*move, *plan, why))
            return fail(SC_ERR_ARGUMENT, std::string("sc_engine_canvas_move: ") + why);
        std::lock_guard<std::mutex> lock(engine->state);
        TransitionCfg &t = engine->transitions[index];
        t.from = from;
        t.how = sc_transition{};
        t.how.mode = SC_TRANSITION_MOVE;
        t.how.seconds = seconds;
        t.move = std::move(plan);
        ++t.serial;
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_watch(sc_engine *engine, int index, int width, int height, int max_fps) {
    return engine_call(engine, "sc_engine_canvas_watch", [&]() -> int {
        if (index < 0 || index >= SC_ENGINE_CANVASES || max_fps < 0)
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_watch: bad slot or rate");
        const bool off = width == 0 && height == 0;
        if (!off && (width < 1 || height < 1 || width > 16384 || height > 16384))
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_watch: size must be 1 to 16384 each way");
        std::lock_guard<std::mutex> lock(engine->state);
        Watch &w = engine->watches[index];
        w.width = width;
        w.height = height;
        w.max_fps = max_fps;
        if (off) {
            w.latest = std::vector<uint8_t>();
            w.latest_w = w.latest_h = 0;
        }
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_take(sc_engine *engine, int index, uint8_t *out, int width, int height, uint64_t *seq,
                                 int *fresh, double *drawn) {
    return engine_call(engine, "sc_engine_canvas_take", [&]() -> int {
        if (!out || !seq || !fresh || index < 0 || index >= SC_ENGINE_CANVASES)
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_take: bad slot or output");
        *fresh = 0;
        std::lock_guard<std::mutex> lock(engine->state);
        const Watch &w = engine->watches[index];
        if (w.seq <= *seq || w.latest_w != width || w.latest_h != height || w.latest.empty()) return SC_OK;
        std::memcpy(out, w.latest.data(), w.latest.size());
        *seq = w.seq;
        *fresh = 1;
        if (drawn) *drawn = w.drawn;
        return SC_OK;
    });
}

SC_API int sc_engine_canvas_missed(sc_engine *engine, int index, uint64_t *missed) {
    return engine_call(engine, "sc_engine_canvas_missed", [&]() -> int {
        if (!missed || index < 0 || index >= SC_ENGINE_CANVASES)
            return fail(SC_ERR_ARGUMENT, "sc_engine_canvas_missed: bad slot or output");
        std::lock_guard<std::mutex> lock(engine->state);
        *missed = engine->watches[index].missed;
        return SC_OK;
    });
}

SC_API int sc_engine_debug_fault(sc_engine *engine, int kind) {
    return engine_call(engine, "sc_engine_debug_fault", [&]() -> int {
        if (kind < 1 || kind > 5) return fail(SC_ERR_ARGUMENT, "sc_engine_debug_fault: kind 1 to 5");
        {
            std::lock_guard<std::mutex> lock(engine->state);
            engine->fault = kind;
        }
        wake(engine);
        return SC_OK;
    });
}
