# lac-lock

A serverless, POSIX-compliant local-first concurrency control and avoidance caching library for multi-agent workspaces.

## Features

- **Lock-State Separation**: Prevents file truncation and JSON corruption by using system-level locks (`flock`) on empty sentinel files, combined with atomic state updates.
- **Cross-Platform Fallback**: Automatically falls back to atomic directory-creation (`mkdir`) locks on platforms or sandboxes where native POSIX `flock` bindings are unavailable (e.g. Windows, Node.js sandboxes).
- **Self-Healing (TTL)**: Employs absolute Unix millisecond epoch timestamps for TTL verification, bypassing timezone/DST issues and automatically evicting zombie locks after a timeout.
- **Avoidance Caching & Auto-Merge**: Prevents blocked agents from wasting compute or LLM tokens in wait loops. Blocked agents write structured action payloads into temporary files which are automatically sorted, merged, and cleaned up by the next active lock holder.

## Installation

```bash
pip install lac-lock
```

## Quick Start

### 1. Basic Locking

```python
from lac_lock import LockManager

# Define lock files and settings
manager = LockManager(
    lock_file="/path/to/workspace/concurrency.lock",
    state_file="/path/to/workspace/concurrency-lock.json",
    ttl_ms=900000  # 15 minutes lease
)

# Acquire lock
success, reason = manager.acquire_lock("Agent_A")
if success:
    try:
        # Perform exclusive file operations
        print("Mutex acquired. Doing work...")
    finally:
        # Release lock
        manager.release_lock("Agent_A")
else:
    print(f"Failed to lock: {reason}")
```

### 2. Using Avoidance Caching and Merging

When Agent B is blocked by Agent A, it can write its payload to the cache and exit instantly without waiting or polling:

```python
# Agent B detects lock is held
success, reason = manager.acquire_lock("Agent_B")
if not success and "held_by_" in reason:
    # Write payload to cache and exit
    manager.write_cache(
        agent_name="Agent_B",
        section="## Tasks",
        content="- [ ] Added task in background."
    )
    print("Locked. Payload cached for auto-merging.")
```

When Agent A (or a subsequent Agent C) next acquires the lock, the manager will automatically scan the cache directory, sort all cached payloads chronologically, merge them into the target document (e.g. `active-context.md`), and clean up the temporary cache files.

## API Documentation

### `LockManager(lock_file, state_file, ttl_ms=900000)`
Initializes the manager.
- `lock_file`: Path to the empty physical sentinel lock file.
- `state_file`: Path to the JSON metadata file tracking lock details.
- `ttl_ms`: Lock expiration lease in milliseconds (default 15 minutes).

### `acquire_lock(agent_name) -> (bool, str)`
Attempts to acquire the lock. Returns `(True, "acquired")` on success, or `(False, reason)` on failure. If the lock is held but has exceeded `ttl_ms`, it evicts the stale lock and returns `(True, "stale_overridden")` while merging any pending cache files.

### `release_lock(agent_name) -> bool`
Releases the lock if it is currently held by `agent_name`. Returns `True` if released successfully, `False` otherwise.

### `write_cache(agent_name, section, content)`
Writes a JSON payload into the directory of `state_file` with a unique timestamped file name.

### `merge_caches(target_document_path)`
Scans for cache files, reads, sorts, merges their payload content under their corresponding markdown section headers, and deletes the files. (This is triggered automatically on successful `acquire_lock`).

## License

MIT
