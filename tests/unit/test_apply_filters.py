"""Structural and logic-pattern tests for the applyFilters pure function in ChartJS.jsx."""

from pathlib import Path

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"


def _source() -> str:
    return JSX_PATH.read_text()


def _apply_filters_body() -> str:
    src = _source()
    start = src.index("function applyFilters(")
    # find the matching closing brace for the function
    end = src.index("\nfunction Dashboard(", start)
    return src[start:end]


def test_apply_filters_function_declared():
    assert "function applyFilters(" in _source()


def test_apply_filters_signature():
    src = _source()
    sig_start = src.index("function applyFilters(")
    sig = src[sig_start : sig_start + 80]
    assert "config" in sig
    assert "filteredBy" in sig
    assert "filterValues" in sig
    assert "filters" in sig


def test_apply_filters_fast_path_empty_filtered_by():
    """When filteredBy is empty, return config reference unchanged (no clone)."""
    body = _apply_filters_body()
    assert "filteredBy.length === 0" in body
    assert "return config" in body


def test_apply_filters_fast_path_before_clone():
    """Fast path guard must appear before JSON.parse(JSON.stringify(config))."""
    body = _apply_filters_body()
    guard_pos = body.index("filteredBy.length === 0")
    clone_pos = body.index("JSON.parse(JSON.stringify(config))")
    assert guard_pos < clone_pos


def test_apply_filters_filters_active_by_filtered_by():
    """Only filters whose id appears in filteredBy are applied."""
    body = _apply_filters_body()
    assert "filteredBy.includes(f.id)" in body
    assert "activeFilters" in body


def test_apply_filters_no_active_filters_returns_config():
    """When no filter definitions match, return config unchanged."""
    body = _apply_filters_body()
    assert "activeFilters.length === 0" in body


def test_apply_filters_clones_config():
    """Config must be deep-cloned before mutation."""
    body = _apply_filters_body()
    assert "JSON.parse(JSON.stringify(config))" in body


def test_apply_filters_dropdown_all_passes_all_data():
    """Dropdown value 'All' must not exclude any data points."""
    body = _apply_filters_body()
    assert '"All"' in body
    assert "return true" in body


def test_apply_filters_dropdown_null_passes_all_data():
    """Null/undefined filterValue must not exclude any data points."""
    body = _apply_filters_body()
    assert "value === undefined || value === null" in body or "value === null" in body


def test_apply_filters_dropdown_filters_by_dimension_equality():
    """Dropdown: include data points where dataPoint[dimension] === selectedOption."""
    body = _apply_filters_body()
    assert "dimVal === value" in body


def test_apply_filters_range_uses_min_max_tuple():
    """Range: include data points where min <= dataPoint[dimension] <= max."""
    body = _apply_filters_body()
    assert "const [min, max] = value" in body
    assert "dimVal >= min" in body
    assert "dimVal <= max" in body


def test_apply_filters_supports_object_data_points():
    """Object data points: read dimension value from point[dimension]."""
    body = _apply_filters_body()
    assert "dimension in point" in body or "point[f.dimension]" in body


def test_apply_filters_falls_back_to_labels_for_scalar_data():
    """Scalar data points: fall back to labels[index] for the dimension value."""
    body = _apply_filters_body()
    assert "labels[labelIndex]" in body or "labels[" in body


def test_apply_filters_keeps_indices_calculation():
    """KeepIndices must be derived via filter() on dataset indices."""
    body = _apply_filters_body()
    assert "keepIndices" in body
    assert ".filter(" in body


def test_apply_filters_applies_to_all_datasets():
    """All datasets must be re-sliced using keepIndices, not just the first."""
    body = _apply_filters_body()
    assert "datasets.map(" in body
    assert "keepIndices.map(" in body


def test_apply_filters_also_filters_labels_array():
    """Labels array must be filtered to match the surviving data indices."""
    body = _apply_filters_body()
    assert "cloned.data.labels" in body
    # The labels reassignment must use keepIndices
    labels_assign_pos = body.index("cloned.data.labels =")
    keep_in_labels = body[labels_assign_pos : labels_assign_pos + 60]
    assert "keepIndices" in keep_in_labels


def test_apply_filters_returns_cloned_config():
    """Function must return the cloned (filtered) config, not the original."""
    body = _apply_filters_body()
    assert "return cloned" in body


def test_apply_filters_range_supports_ordinal_index_labels():
    body = _apply_filters_body()
    assert "f.indexLabels" in body
    assert "const idx = f.indexLabels.indexOf(String(dimVal))" in body
    assert "return idx >= Math.round(min) && idx <= Math.round(max)" in body


def test_apply_filters_uses_labels_length_as_shared_axis_reference():
    body = _apply_filters_body()
    assert "const refLen = cloned.data.labels ? cloned.data.labels.length : sampleData.length" in body


def test_apply_filters_keeps_dataset_lengths_aligned_to_available_points():
    body = _apply_filters_body()
    assert "keepIndices.filter((i) => i < ds.data.length).map((i) => ds.data[i])" in body


def test_apply_filters_uses_first_dataset_as_sampling_reference():
    body = _apply_filters_body()
    assert "const firstDataset = cloned.data.datasets[0]" in body
    assert "const sampleData = firstDataset ? firstDataset.data : []" in body


def test_apply_filters_respects_range_rounding_for_index_labels():
    body = _apply_filters_body()
    assert "Math.round(min)" in body
    assert "Math.round(max)" in body


def test_apply_filters_returns_true_for_unknown_filter_types():
    body = _apply_filters_body()
    assert "return true;" in body
    assert 'if (f.type === "range")' in body
    assert body.rfind("return true;") > body.index('if (f.type === "range")')
