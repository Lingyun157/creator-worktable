"""Test Bilibili download flow via API."""
import httpx
import time

url = 'https://www.bilibili.com/video/BV1GJ411x7h7'
print('解析 B站视频...')
resp = httpx.post('http://127.0.0.1:8000/api/v1/parse', json={'url': url}, timeout=120)
data = resp.json().get('data', {})
print('  title:', data.get('title', '')[:40])
print('  parse_source:', data.get('parse_source'))

items = data.get('items', [])
if items:
    item = items[0]
    extra = item.get('extra', {}) or {}
    print('  bvid:', extra.get('bvid'))
    print('  cid:', extra.get('cid'))
    print('  native:', extra.get('native'))
    
    print()
    print('开始下载...')
    t0 = time.time()
    resp2 = httpx.post('http://127.0.0.1:8000/api/v1/downloads', json={
        'url': url,
        'media_type': 'video',
        'quality': '80',
    }, timeout=120)
    dl_data = resp2.json().get('data', {})
    task_ids = [t['id'] for t in dl_data.get('tasks', [])]
    print(f'  任务: {task_ids}')
    
    if task_ids:
        tid = task_ids[0]
        for i in range(90):
            time.sleep(2)
            r = httpx.get(f'http://127.0.0.1:8000/api/v1/tasks/{tid}', timeout=10)
            td = r.json().get('data', {})
            status = td.get('status')
            progress = td.get('progress', 0)
            speed = td.get('speed')
            speed_str = f'{speed/1024:.0f} KB/s' if speed else 'N/A'
            print(f'  {status} | {progress:.1f}% | {speed_str}')
            if status in ('success', 'failed', 'canceled'):
                elapsed = time.time() - t0
                print(f'  最终: {status}, 耗时: {elapsed:.1f}s')
                err = td.get('error_message')
                if err:
                    print(f'  错误: {err[:300]}')
                break
