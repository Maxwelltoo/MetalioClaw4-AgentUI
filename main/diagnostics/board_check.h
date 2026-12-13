#pragma once
#include <cstddef>
#include <cstdint>
namespace diagnostics {
int ConsumeCellularBoot();
bool StartCellularBoot();
void AcceptCommand(const uint8_t* line, size_t size);
void ReportBattery();
}
