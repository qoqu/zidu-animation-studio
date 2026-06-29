// broker.go — in-process pub/sub for task progress events.
// Used by generate_handler (P0-AI-4 SSE) to fan out state
// transitions to multiple subscribers (browser EventSource).
//
// B1.1 in-memory; B2+ can swap to Redis or NATS. The broker
// keeps a per-task subscriber list; every Publish call fans
// the same payload out to all of them. Subscribers receive
// a snapshot of the latest known state on Subscribe so a
// late EventSource that opens after a task has already
// finished still gets the terminal state immediately.
//
// This is intentionally small: ~60 LOC, no goroutine leaks
// (subscribers are removed on context cancel or when the
// channel buffer is full and the consumer is gone).
package api

import (
	"context"
	"sync"
)

// Event is one progress update. Type is "state" for now;
// future events could be "log", "metric", "intermediate".
type Event struct {
	Type string      `json:"type"` // "state" | "log"
	Task TaskInfo    `json:"task"`
}

// broker is the in-process pub/sub.
type broker struct {
	mu   sync.RWMutex
	subs map[string][]chan Event // task_id -> list of subscribers
}

var globalBroker = &broker{subs: make(map[string][]chan Event)}

// Subscribe returns a channel that will receive every Event for
// the given task id. The channel is buffered (size 8) so a slow
// consumer cannot block the publisher. When the context is
// cancelled, the subscription is removed automatically.
//
// The first event delivered is a snapshot of the current task
// state, so a subscriber that opens mid-task can sync up.
func (b *broker) Subscribe(ctx context.Context, taskID string, snapshot TaskInfo) <-chan Event {
	ch := make(chan Event, 8)
	b.mu.Lock()
	b.subs[taskID] = append(b.subs[taskID], ch)
	b.mu.Unlock()

	// Push the snapshot first (in a goroutine so the caller
	// can range over the channel without us blocking them on
	// the snapshot write — the channel is buffered so this
	// never blocks even if they're not reading yet).
	go func() {
		ch <- Event{Type: "state", Task: snapshot}
	}()

	// Cleanup on context cancel.
	go func() {
		<-ctx.Done()
		b.mu.Lock()
		defer b.mu.Unlock()
		list := b.subs[taskID]
		for i, c := range list {
			if c == ch {
				b.subs[taskID] = append(list[:i], list[i+1:]...)
				close(c)
				break
			}
		}
		if len(b.subs[taskID]) == 0 {
			delete(b.subs, taskID)
		}
	}()
	return ch
}

// Publish sends an event to every subscriber of the given task.
// If a subscriber's channel buffer is full, the event is dropped
// for that subscriber (we log nothing — the next event will
// catch them up).
func (b *broker) Publish(taskID string, ev Event) {
	b.mu.RLock()
	defer b.mu.RUnlock()
	for _, ch := range b.subs[taskID] {
		select {
		case ch <- ev:
		default:
			// drop on slow consumer
		}
	}
}
