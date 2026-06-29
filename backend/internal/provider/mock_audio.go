// mock_audio.go is a placeholder audio provider for v5.
//
// v5.0 ships the Audio provider type so the workflow
// orchestration can reference `audio:dashscope:sambert` (or
// future real backends) without rework, but the real
// DashScope CosyVoice TTS service is WebSocket-based
// (`wss://dashscope.aliyuncs.com/api-ws/v1/inference`) and
// v5.0 does not yet ship the gorilla/websocket client wiring.
//
// The mock implementation satisfies the Provider interface
// and produces a small synthetic WAV (silence + header) so
// the workflow can run end-to-end. Replace it with a real
// implementation in v5.1 — the Sambert HTTP endpoint and
// Edge-TTS (Microsoft, no auth) are both candidates.
//
// Wire format reference:
//   - DashScope CosyVoice v3 real-time (WebSocket):
//     wss://dashscope.aliyuncs.com/api-ws/v1/inference
//   - DashScope Sambert (HTTP, sync, returns MP3 bytes):
//     POST /api/v1/services/audio/tts with model=sambert-*
//   - Edge-TTS (Microsoft, no key, WebSocket):
//     wss://speech.platform.bing.com/consumer/speech/synthesize
package provider

import (
	"bytes"
	"context"
	"encoding/binary"
	"fmt"
	"math"
	"time"
)

const mockAudioSampleRate = 22050

type mockAudio struct {
	model string
}

func NewMockAudio(model string) *mockAudio {
	return &mockAudio{model: model}
}

func (m *mockAudio) Name() string         { return Key(TypeAudio, "mock", m.model) }
func (m *mockAudio) Type() ProviderType   { return TypeAudio }
func (m *mockAudio) Vendor() string       { return "mock" }
func (m *mockAudio) Model() string        { return m.model }

func (m *mockAudio) Capabilities() []Capability {
	return []Capability{CapTTS}
}

func (m *mockAudio) HasCapability(cap Capability) bool {
	return cap == CapTTS
}

// HealthCheck is a no-op; mock always healthy.
func (m *mockAudio) HealthCheck(ctx context.Context) error {
	return nil
}

// Generate synthesizes a 1-second silent WAV with the
// requested text length encoded into the duration. The
// bytes are valid PCM-WAV so the downstream stage can
// probe-parse without conditional branches.
func (m *mockAudio) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	start := time.Now()

	// Duration scales with text length: 1s baseline + 50ms
	// per character, capped at 30s. This keeps the mock
	// output proportional to the input without burning
	// real time.
	dur := 1.0 + 0.05*float64(len(req.Prompt))
	if dur > 30.0 {
		dur = 30.0
	}

	wavBytes, err := synthesizeSilentWAV(dur)
	if err != nil {
		return GenerationResponse{}, err
	}

	return GenerationResponse{
		Outputs: []Output{{
			Bytes:       int64(len(wavBytes)),
			MimeType:    "audio/wav",
			DurationSec: int(math.Ceil(dur)),
		}},
		CostRMB:    0,
		DurationMs: time.Since(start).Milliseconds(),
		RawMeta: map[string]interface{}{
			"model":      m.model,
			"mock":       true,
			"text_chars": len(req.Prompt),
			"audio_base64": wavBytes, // the workflow stage can persist this; the storage layer can write to disk
		},
	}, nil
}

func (m *mockAudio) Close() error {
	return nil
}

// EstimateCost returns 0 (mock providers are free).
func (m *mockAudio) EstimateCost(req GenerationRequest) float64 {
	return 0
}

// synthesizeSilentWAV builds a PCM-WAV byte stream of silence
// at 22050 Hz mono 16-bit. Header is the standard 44-byte
// RIFF/WAVE container.
func synthesizeSilentWAV(seconds float64) ([]byte, error) {
	const bitsPerSample = 16
	const numChannels = 1
	numSamples := int(float64(mockAudioSampleRate) * seconds)
	dataSize := numSamples * numChannels * bitsPerSample / 8
	fileSize := 36 + dataSize

	buf := &bytes.Buffer{}
	// RIFF header
	if err := binary.Write(buf, binary.LittleEndian, []byte("RIFF")); err != nil {
		return nil, fmt.Errorf("write RIFF: %w", err)
	}
	if err := binary.Write(buf, binary.LittleEndian, uint32(fileSize)); err != nil {
		return nil, err
	}
	if err := binary.Write(buf, binary.LittleEndian, []byte("WAVE")); err != nil {
		return nil, fmt.Errorf("write WAVE: %w", err)
	}
	// fmt chunk
	if err := binary.Write(buf, binary.LittleEndian, []byte("fmt ")); err != nil {
		return nil, err
	}
	if err := binary.Write(buf, binary.LittleEndian, uint32(16)); err != nil { // fmt size
		return nil, err
	}
	if err := binary.Write(buf, binary.LittleEndian, uint16(1)); err != nil { // PCM
		return nil, err
	}
	if err := binary.Write(buf, binary.LittleEndian, uint16(numChannels)); err != nil {
		return nil, err
	}
	if err := binary.Write(buf, binary.LittleEndian, uint32(mockAudioSampleRate)); err != nil {
		return nil, err
	}
	byteRate := mockAudioSampleRate * numChannels * bitsPerSample / 8
	if err := binary.Write(buf, binary.LittleEndian, uint32(byteRate)); err != nil {
		return nil, err
	}
	blockAlign := numChannels * bitsPerSample / 8
	if err := binary.Write(buf, binary.LittleEndian, uint16(blockAlign)); err != nil {
		return nil, err
	}
	if err := binary.Write(buf, binary.LittleEndian, uint16(bitsPerSample)); err != nil {
		return nil, err
	}
	// data chunk
	if err := binary.Write(buf, binary.LittleEndian, []byte("data")); err != nil {
		return nil, err
	}
	if err := binary.Write(buf, binary.LittleEndian, uint32(dataSize)); err != nil {
		return nil, err
	}
	// silence samples
	zeros := make([]byte, 4096)
	remaining := dataSize
	for remaining > 0 {
		n := remaining
		if n > len(zeros) {
			n = len(zeros)
		}
		buf.Write(zeros[:n])
		remaining -= n
	}
	return buf.Bytes(), nil
}

func init() {
	// Register the mock audio provider. Real Sambert /
	// CosyVoice provider goes here in v5.1.
	_ = Register(NewMockAudio("mock-tts"))
}
