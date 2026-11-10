import os
from pathlib import Path


def root():
    path = Path(os.getenv('AGENT_STORAGE_DIR') or Path(__file__).resolve().parents[2]/'data/agent-private').resolve()
    public = Path(__file__).resolve().parents[3]/'chemai-frontend/dist'
    if path.is_relative_to(public.resolve()):
        raise ValueError('Agent存储不可放在静态资源目录')
    path.mkdir(parents=True, exist_ok=True)
    return path
