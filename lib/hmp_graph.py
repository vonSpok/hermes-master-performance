"""Offline DAG estimator. It never executes or dispatches tasks."""
import json
import math
import sys


def _finite(value):
    try:
        if math.isfinite(value):
            return value
    except OverflowError:
        pass
    raise ValueError('DAG numeric overflow: use larger time units or rescale inputs')


def analyze(graph):
    if not isinstance(graph, dict) or not isinstance(graph.get('tasks'), list) or not graph['tasks']:
        raise ValueError('tasks must be a nonempty list')
    cost = graph.get('dispatch_cost', 0)
    def number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and _finite(value) >= 0
    if not number(cost):
        raise ValueError('dispatch_cost must be finite and nonnegative')
    tasks = {}
    for task in graph['tasks']:
        if not isinstance(task, dict):
            raise ValueError('task must be an object')
        name = task.get('id')
        if not isinstance(name, str) or not name.strip() or name in tasks:
            raise ValueError('task ids must be unique nonempty strings')
        if not number(task.get('duration')):
            raise ValueError('duration must be finite and nonnegative')
        deps = task.get('deps')
        if not isinstance(deps, list) or any(not isinstance(d, str) for d in deps) or len(set(deps)) != len(deps):
            raise ValueError('deps must be a list of unique ids')
        tasks[name] = task
    if len([t for t in tasks.values() if t.get('kind') == 'qa']) != 1:
        raise ValueError('exactly one mandatory qa task is required')
    qa = next(n for n, t in tasks.items() if t.get('kind') == 'qa')
    children = {n: [] for n in tasks}
    indegree = {}
    for name, task in tasks.items():
        for dep in task['deps']:
            if dep not in tasks or dep == name:
                raise ValueError('unknown or self dependency')
            children[dep].append(name)
        indegree[name] = len(task['deps'])
    ready = sorted(n for n in tasks if not indegree[n])
    order = []
    while ready:
        name = ready.pop(0)
        order.append(name)
        for child in children[name]:
            indegree[child] -= 1
            if not indegree[child]:
                ready.append(child)
                ready.sort()
    if len(order) != len(tasks):
        raise ValueError('dependency graph contains a cycle')
    if any(not children[n] for n in tasks if n != qa) or children[qa]:
        raise ValueError('qa must be the sole sink')
    early, finish = {}, {}
    for n in order:
        early[n] = max((finish[d] for d in tasks[n]['deps']), default=0)
        finish[n] = _finite(early[n] + cost + tasks[n]['duration'])
    late = {}
    for n in reversed(order):
        late[n] = _finite(min((late[c] for c in children[n]), default=finish[qa]) - cost - tasks[n]['duration'])
    path = [qa]
    while tasks[path[-1]]['deps']:
        n = path[-1]
        predecessor = max(tasks[n]['deps'], key=lambda d: (finish[d], d))
        path.append(predecessor)
    path.reverse()
    return {'makespan': finish[qa], 'critical_path': path,
            'bottlenecks': [n for n in order if math.isclose(late[n], early[n], rel_tol=0, abs_tol=1e-9)],
            'tasks': {n: {'earliest_start': early[n], 'earliest_finish': finish[n],
                          'latest_start': late[n], 'slack': max(0, late[n] - early[n])} for n in order}}


def compare(graph, groups):
    separate = analyze(graph)
    tasks = {t['id']: t for t in graph['tasks']}
    if not isinstance(groups, list):
        raise ValueError('groups must be a list')
    mapping = {n: n for n in tasks}
    used = set()
    for index, group in enumerate(groups):
        if not isinstance(group, list) or len(group) < 2 or any(not isinstance(n, str) or n not in tasks for n in group):
            raise ValueError('each group needs at least two known task ids')
        if len(set(group)) != len(group) or used.intersection(group):
            raise ValueError('group members must be unique')
        if any(tasks[n].get('kind') == 'qa' for n in group):
            raise ValueError('qa cannot be grouped')
        if any(set(tasks[n]['deps']) != set(tasks[group[0]]['deps']) for n in group):
            raise ValueError('group members must have identical dependencies')
        # Generate names disjoint from user-supplied ids.
        name = f'@group:{index}'
        while name in tasks or name in mapping.values():
            name += '@'
        for n in group:
            mapping[n] = name
        used.update(group)
    batches = {}
    for name, task in tasks.items():
        key = mapping[name]
        if key not in batches:
            batches[key] = {'id': key, 'duration': task['duration'],
                            'deps': list(dict.fromkeys(mapping[d] for d in task['deps']))}
            if task.get('kind') == 'qa':
                batches[key]['kind'] = 'qa'
        else:
            batches[key]['duration'] = max(batches[key]['duration'], task['duration'])
    joined = analyze({'tasks': list(batches.values()), 'dispatch_cost': graph.get('dispatch_cost', 0)})
    cost = graph.get('dispatch_cost', 0)
    separate['dispatch_overhead_total'] = _finite(len(tasks) * cost)
    joined['dispatch_overhead_total'] = _finite(len(batches) * cost)
    if joined['makespan'] < separate['makespan']:
        decision = 'join'
    elif joined['makespan'] > separate['makespan']:
        decision = 'separate'
    elif joined['dispatch_overhead_total'] < separate['dispatch_overhead_total']:
        decision = 'join'
    else:
        decision = 'tie'
    return {'separate': separate, 'joined': joined, 'decision': decision,
            'group_mapping': mapping}


def concurrency_experiment():
    """Controlled dummy-thread experiment; no real work or dispatch occurs."""
    import threading

    def run(joined):
        barrier = threading.Barrier(4, timeout=3)
        fast_done, slow_done, release, successor = (threading.Event() for _ in range(4))
        def fast():
            barrier.wait()
            fast_done.set()
        def slow():
            barrier.wait()
            if release.wait(3):
                slow_done.set()
        def downstream():
            barrier.wait()
            if not fast_done.wait(3):
                return
            if joined and not slow_done.wait(3):
                return
            successor.set()
        threads = [threading.Thread(target=fn) for fn in (fast, slow, downstream)]
        for thread in threads:
            thread.start()
        try:
            barrier.wait()
            if not fast_done.wait(3):
                raise RuntimeError('fast worker did not complete')
            before = successor.wait(0.2 if joined else 3)
            if slow_done.is_set():
                raise RuntimeError('slow worker escaped release barrier')
        finally:
            release.set()
            for thread in threads:
                thread.join(4)
        if any(thread.is_alive() for thread in threads) or not slow_done.is_set() or not successor.is_set():
            raise RuntimeError('experiment did not complete')
        return before
    return {'independent_successor_before_slow': run(False),
            'joined_successor_before_slow': run(True)}


def main():
    try:
        if len(sys.argv) != 2:
            raise ValueError('usage: python hmp_graph.py graph.json')
        with open(sys.argv[1], encoding='utf-8') as source:
            graph = json.load(source)
        result = compare(graph, graph['groups']) if isinstance(graph, dict) and 'groups' in graph else analyze(graph)
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
        return 0
    except (OSError, ValueError, OverflowError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
