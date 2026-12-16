// g++ -std=c++20 -Imain/display/agent_ui terminal/tests/home_controller.cc main/display/agent_ui/apps/home/home_controller.cc -o /tmp/test-home
#include "apps/home/home_controller.h"
#include <cassert>
using namespace agent_ui;
using namespace agent_ui::home;
int main() {
    Controller controller;
    int toggles = 0;
    AgentState rendered = AgentState::Idle;
    auto activate = [&] {
        controller.Activate([&](const ViewState& state) { rendered = state.agent_state; },
            [&](const Command& command) {
                if (command.type == CommandType::ToggleListening) ++toggles;
            });
    };
    activate();
    controller.HandleIntent(Intent::ToggleListening()); // unavailable backend, no reply
    if (toggles != 1 || rendered != AgentState::Idle) return 1;
    controller.Deactivate();
    activate();
    assert(rendered == AgentState::Idle);
    controller.HandleIntent(Intent::ToggleListening());
    controller.HandleEvent(Event::AgentStateChanged(AgentState::Connecting));
    assert(rendered == AgentState::Connecting);
    controller.HandleEvent(Event::AgentStateChanged(AgentState::Listening));
    controller.HandleIntent(Intent::ToggleListening());
    assert(toggles == 3 && rendered == AgentState::Listening);
    controller.HandleEvent(Event::AgentStateChanged(AgentState::Idle));
    assert(rendered == AgentState::Idle);
}
