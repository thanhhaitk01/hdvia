"""Bounded task admission and same-host execution exclusion.

No permission changes, provider access, concurrency across different tasks,
or exactly-once external effect claim. Shared QA uses the existing database
guard, not this local guard.
"""
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from hashlib import sha256
import fcntl
from research_brain import task_identity


def admission(tasks, scan_cap):
    """Keep first exact replay; hold all variants of a conflicting task ID.

    Compare full input except creation timestamp. Materialize only the
    existing bounded scan window, before any provider calls or mutations.
    """
    unique={}
    blocked=set()
    duplicates=0
    for task in islice(tasks,scan_cap):
        if not isinstance(task,dict):
            raise ValueError("Invalid research task")
        key=task.get("task_id") or task_identity(task)
        if not isinstance(key,str) or not key:
            raise ValueError("Invalid research task ID")
        signature={k:v for k,v in task.items() if k!="created_at"}
        if key in unique:
            if unique[key][0]==signature:
                duplicates+=1
            else:
                blocked.add(key)
        else:
            unique[key]=(signature,task)
    return [dict(task) for key,(_,task) in unique.items() if key not in blocked],duplicates,len(blocked)


@contextmanager
def local_execution_guard(root,task_id):
    """Exclude simultaneous attempts of one ID on the same shared filesystem.

    Lock files are deliberately retained: unlinking a locked inode could allow
    a second process to acquire a new inode. No distributed lease or cooldown.
    """
    if not isinstance(task_id,str) or not task_id:
        raise ValueError("Invalid research task ID")
    directory=Path(root)/"data"/"warehouse"/"research_task_locks"
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/(sha256(task_id.encode("utf-8")).hexdigest()+".lock")
    with path.open("a+b") as stream:
        try:
            fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(stream.fileno(),fcntl.LOCK_UN)
