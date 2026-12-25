// Shared by engine.cpp and gl_engine.cpp: how an engine gives up or lets go of a broken device, and the gate each
// Python call goes through. Included once by each, inside its unnamed namespace and after its drop_gpu.
#pragma once

void give_up(sc_engine &e, const std::string &why) {
    drop_gpu(e);
    e.kept_sources.clear();
    e.kept_draws.clear();
    e.kept_looks.clear();
    e.kept_masks.clear();
    e.kept_shaders.clear();
    e.kept_snapshot.reset();
    e.dead.store(true);
    {
        std::lock_guard<std::mutex> lock(e.state);
        e.stats.faulted = 1;
        e.uploads.clear();
        e.spare.clear();
        e.rests.clear();
        e.looks.clear();
        e.masks.clear();
        e.shaders.clear();
    }
    log_line(SC_LOG_ERROR, "engine: " + why + "; the engine has stopped (SprigCast's own engine takes over)");
    e.changed.notify_all();
}

// After a fault or a lost card: let go of the device. The next frame builds a new one.
void teardown(sc_engine &e, const std::string &why) {
    log_line(SC_LOG_ERROR, "engine: " + why + "; rebuilding the device");
    drop_gpu(e);
    e.lost = true;
    const int64_t now = qpc();
    e.rebuild_times.push_back(now);
    while (!e.rebuild_times.empty() && now - e.rebuild_times.front() > 60 * qpf()) e.rebuild_times.pop_front();
    if (static_cast<int>(e.rebuild_times.size()) > REBUILDS_PER_MINUTE)
        give_up(e, "more than " + std::to_string(REBUILDS_PER_MINUTE) + " rebuilds in a minute");
}

template <typename F>
int engine_call(sc_engine *e, const char *name, F &&body) {
    if (!e) return fail(SC_ERR_ARGUMENT, std::string(name) + ": no engine");
    if (e->dead.load()) return fail(SC_ERR_FAULTED, std::string(name) + ": the engine stopped after repeated faults");
    return guarded(name, body);
}
