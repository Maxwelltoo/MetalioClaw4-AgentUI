#include "../main/terminal_host/nas_snapshot.h"
#include <cassert>

int main() {
    agent_ui::terminal::NasSnapshot cache;
    terminal_snapshot_t data{};
    assert(!strcmp(cache.Read(&data, 1), "offline"));
    uint8_t sample[] = {1, 0,30, 0,68, 0,7, 0,61, 0,13, 0,16, 0,22, 0,0, 0,1, 0,0};
    assert(cache.Accept(sample, sizeof(sample), 0));
    assert(!cache.Read(&data, 44999999));
    assert(data.count == 11 && data.fields[10].value == 44 && data.fields[8].value == 1);
    assert(!cache.Accept(sample, 20, 44000000));
    sample[2] = 101;
    assert(!cache.Accept(sample, 21, 44000000));
    assert(!strcmp(cache.Read(&data, 45000000), "stale"));
    sample[2] = 0;
    sample[5] = sample[6] = 255;
    assert(cache.Accept(sample, 21, 50000000));
    assert(!cache.Read(&data, 50000001));
    assert(data.count == 10 && !strcmp(data.fields[2].key, "vol2"));
}
