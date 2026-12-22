from vr.eval import depth, Plan, replace, asdict, save, read


def lock():
    f = Plan(**read("bench/choice.json"))
    c = Plan()
    d = depth(f.bm)
    h = replace(f, rerank=10)
    pre = replace(f, policy="pre")
    i = replace(h, policy="pre", migration_bonus=1.2)
    groups = dict(
        A=replace(c, vec=0),
        B=replace(c, bm=0),
        C=c,
        D=d,
        E=replace(d, cap=f.cap),
        F=f,
        G=replace(f, dynamic=True),
        H=h,
        I=i,
        Post=replace(f, policy="post"),
        Boost=replace(f, policy="boost"),
        Pre=pre,
        PreMig=replace(pre, migration_bonus=1.2),
        Exact=replace(pre, exact_bonus=1.15),
    )
    save("bench/plans.json", {k: asdict(p) for k, p in groups.items()})


if __name__ == "__main__":
    lock()
