import copy
import pytest
from backend import discovery_v5 as v5
from benchmarks.discovery_v5 import plan
from benchmarks.discovery_source_aligned import source_plan

def test_source_method_alignment_is_separate_and_unicode_safe():
    old=copy.deepcopy(plan("Sanchez-Acedo_2023"))
    p=source_plan("Sanchez-Acedo_2023")
    ls=v5.lanes(p)
    assert p["eligibility"]["year_range"]==[2018,2022]
    assert any("realidad extendida" in r["query"] and "periodismo" in r["query"] for r in ls)
    assert all("virtual reality" not in r["query"] for r in ls)
    assert plan("Sanchez-Acedo_2023")==old
    p["blocks"][0][0]="comunicación"
    v5.checked_plan(p)
    p["blocks"][0][0]='comunicación" OR *'
    with pytest.raises(ValueError):v5.checked_plan(p)

def test_original_included_review_policy_is_not_overridden():
    p=source_plan("Low_2023")
    assert p["eligibility"]["exclude_title_any"]==[]
    assert "systematic review" in plan("Low_2023")["eligibility"]["exclude_title_any"]
    assert p["blocked_graph_dois"]==plan("Low_2023")["blocked_graph_dois"]
