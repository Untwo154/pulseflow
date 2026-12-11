namespace PulseFlowSensors;

/// <summary>
/// Layout of the shared memory block (little endian), version 1.
/// Header (64 bytes):
///   0  uint32 magic 'PFS1' (0x31534650)
///   4  uint32 layout version (1)
///   8  uint64 sequence (seqlock: odd while writing)
///  16  int64  update time, FILETIME UTC
///  24  uint32 entry count
///  28  uint32 flags (bit0 elevated, bit1 PawnIO present, bit2 CPU temp valid)
///  32  float  CPU package temperature, °C (NaN if absent)
///  36  float  CPU max core temperature, °C (NaN if absent)
///  40  float  GPU hot spot temperature, °C (NaN if absent)
///  44  uint32 service process id
///  48..63 reserved
/// Entries from offset 64, 64 bytes each, up to MaxEntries:
///   0 uint8 hardware type, 1 uint8 sensor type, 2 uint16 reserved,
///   4 float value, 8 char[56] UTF-8 name "Hardware/Sensor", zero padded.
/// </summary>
public static class SharedLayout
{
    public const uint Magic = 0x31534650;
    public const uint Version = 1;
    public const int HeaderSize = 64;
    public const int EntrySize = 64;
    public const int MaxEntries = 128;
    public const int TotalSize = 16384;
    public const string GlobalName = "Global\\PulseFlowSensors";
    public const string LocalName = "Local\\PulseFlowSensors";
    public const uint FlagElevated = 1, FlagPawnIO = 2, FlagCpuTemp = 4;
}

public record struct SensorEntry(byte HardwareType, byte SensorType, float Value, string Name);

public sealed record SensorSnapshot(float CpuPackage, float CpuCoreMax, float GpuHotSpot, uint Flags, IReadOnlyList<SensorEntry> Entries);
