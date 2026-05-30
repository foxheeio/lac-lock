import os
import json
import time
import glob

# Detect fcntl availability (Unix-only)
has_fcntl = False
try:
    import fcntl
    has_fcntl = True
except ImportError:
    pass

class PhysicalLock:
    def __init__(self, lock_file, dir_lock):
        self.lock_file = lock_file
        self.dir_lock = dir_lock
        self.fd = None

    def acquire(self):
        if has_fcntl:
            os.makedirs(os.path.dirname(self.lock_file), exist_ok=True)
            try:
                self.fd = open(self.lock_file, "a+", encoding="utf-8")
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except (BlockingIOError, IOError):
                if self.fd:
                    self.fd.close()
                    self.fd = None
                return False
        else:
            try:
                os.makedirs(self.dir_lock)
                return True
            except FileExistsError:
                return False

    def release(self):
        if has_fcntl:
            if self.fd:
                try:
                    fcntl.flock(self.fd, fcntl.LOCK_UN)
                except IOError:
                    pass
                self.fd.close()
                self.fd = None
        else:
            try:
                os.rmdir(self.dir_lock)
            except FileNotFoundError:
                pass

class LockManager:
    def __init__(self, lock_file, state_file, ttl_ms=900000):
        self.lock_file = lock_file
        self.dir_lock = lock_file + ".dir"
        self.state_file = state_file
        self.ttl_ms = ttl_ms

    def _get_current_time_ms(self):
        return int(time.time() * 1000)

    def _read_json(self):
        if not os.path.exists(self.state_file):
            return {"lock": False, "holder": "", "last_updated": 0}
        try:
            with open(self.state_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return {"lock": False, "holder": "", "last_updated": 0}

    def _write_json(self, data):
        os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
        temp_file = self.state_file + f".tmp.{os.getpid()}"
        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_file, self.state_file)
        except Exception as e:
            if os.path.exists(temp_file):
                os.remove(temp_file)
            raise e

    def write_cache(self, agent_name, section, content):
        timestamp = self._get_current_time_ms()
        cache_dir = os.path.dirname(self.state_file)
        cache_path = os.path.join(cache_dir, f".cache_{agent_name}_{timestamp}.json.tmp")
        cache_data = {
            "timestamp": timestamp,
            "holder": agent_name,
            "action": "append_active_context",
            "payload": {
                "section": section,
                "content": content
            }
        }
        os.makedirs(cache_dir, exist_ok=True)
        temp_file = cache_path + f".tmp.{os.getpid()}"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(cache_data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_file, cache_path)

    def merge_caches(self, target_document_path):
        cache_dir = os.path.dirname(self.state_file)
        pattern = os.path.join(cache_dir, ".cache_*.json.tmp")
        cache_files = glob.glob(pattern)
        if not cache_files:
            return

        caches = []
        for f_path in cache_files:
            try:
                with open(f_path, "r", encoding="utf-8") as f:
                    caches.append((f_path, json.load(f)))
            except Exception:
                pass

        caches.sort(key=lambda x: x[1].get("timestamp", 0))

        if not os.path.exists(target_document_path):
            return

        try:
            with open(target_document_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except IOError:
            return

        merged_files = []
        for f_path, cache in caches:
            payload = cache.get("payload", {})
            section_name = payload.get("section")
            content = payload.get("content")
            if not section_name or not content:
                continue

            found_section = False
            target_idx = -1
            for i, line in enumerate(lines):
                if line.strip().startswith(section_name):
                    found_section = True
                    target_idx = i
                    break

            if found_section:
                insert_str = content if content.endswith("\n") else content + "\n"
                lines.insert(target_idx + 1, insert_str)
                merged_files.append(f_path)

        if merged_files:
            try:
                with open(target_document_path, "w", encoding="utf-8") as f:
                    f.writelines(lines)
                for path in merged_files:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            except IOError:
                pass

    def acquire_lock(self, agent_name, target_document_path=None):
        lock_data = self._read_json()
        curr_time = self._get_current_time_ms()
        
        if lock_data.get("lock", False):
            last_updated = lock_data.get("last_updated", 0)
            if curr_time - last_updated <= self.ttl_ms:
                return False, f"held_by_{lock_data.get('holder', 'unknown')}"

        plock = PhysicalLock(self.lock_file, self.dir_lock)
        if not plock.acquire():
            return False, "physical_lock_busy"

        try:
            lock_data = self._read_json()
            is_locked = lock_data.get("lock", False)
            last_updated = lock_data.get("last_updated", 0)
            is_stale = is_locked and (curr_time - last_updated > self.ttl_ms)
            
            if not is_locked or is_stale:
                lock_data["lock"] = True
                lock_data["holder"] = agent_name
                lock_data["last_updated"] = curr_time
                self._write_json(lock_data)
                
                if target_document_path:
                    try:
                        self.merge_caches(target_document_path)
                    except Exception:
                        pass

                return True, "acquired" if not is_stale else "stale_overridden"
            else:
                return False, f"held_by_{lock_data.get('holder', 'unknown')}"
        finally:
            plock.release()

    def release_lock(self, agent_name):
        plock = PhysicalLock(self.lock_file, self.dir_lock)
        if not plock.acquire():
            return False

        try:
            lock_data = self._read_json()
            if lock_data.get("holder") == agent_name:
                lock_data["lock"] = False
                lock_data["holder"] = ""
                lock_data["last_updated"] = 0
                self._write_json(lock_data)
                return True
            return False
        finally:
            plock.release()
