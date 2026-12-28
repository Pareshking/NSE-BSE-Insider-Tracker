def run(read, keys):
    for k in keys('clean/current/'):
        d = read(k) if k.endswith('.parquet') else None
        if d is not None:
            print(k, d.shape, list(d.columns))
    for p in ('artifacts/', 'research/', 'archive/', 'reference/'):
        print(p, sorted({'/'.join(k.split('/')[:3]) for k in keys(p)})[:80])
