from orca.adapters.albatross import AlbatrossAdapter


def em(freq, mod="not yet identified", band="Amateur 2 m", conf=None):
    return {"freq_mhz": freq, "bw_khz": 12.5, "snr_db": 20, "mod": mod, "conf": conf, "band": band, "params": {}}


def test_new_identified_and_lost():
    a = AlbatrossAdapter("N1", "http", lost_s=60)
    out = []
    a.ingest([em(145.5), em(162.0, band="outside listed allocations")], out.append, now=0)
    assert [e.cls for e in out] == ["albatross.emitter.new"] * 2
    assert out[1].severity == "medium"
    out.clear()
    a.ingest([em(145.5, "NFM / analogue FM", conf=0.75)], out.append, now=10)
    assert [e.cls for e in out] == ["albatross.emitter.identified"]
    assert out[0].data["mod"] == "NFM / analogue FM"
    out.clear()
    a.ingest([em(145.5, "NFM / analogue FM", conf=0.75)], out.append, now=100)
    assert [e.cls for e in out] == ["albatross.emitter.lost"]
    assert out[0].data["freq_mhz"] == 162.0


def test_off_by_default():
    assert AlbatrossAdapter("N1").health == "off"
