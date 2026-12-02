"""Expand declared dependencies into immutable, request-local nodes."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from ..contracts import CalculationRequest, Parameters, _freeze_parameters
from ..errors import CalculationUnsupportedError, RequestInvalidError
from .calculation import Calculation, CalculationDefinition, Dependency, SeriesInput

if TYPE_CHECKING:
    from .registry import CalculationRegistry


@dataclass(frozen=True, slots=True)
class CalculationNode:
    node_index: int
    definition: CalculationDefinition
    parameters: Parameters
    calculation: Calculation
    dependencies: Mapping[str, int]
    series_input: SeriesInput | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "parameters", _freeze_parameters(self.parameters))
        object.__setattr__(self, "dependencies", MappingProxyType(dict(self.dependencies)))


@dataclass(frozen=True, slots=True)
class CalculationPlan:
    nodes: tuple[CalculationNode, ...]
    instances: tuple[tuple[int, int], ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "nodes", tuple(self.nodes))
        object.__setattr__(self, "instances", tuple(tuple(item) for item in self.instances))


def expand_dependencies(registry: CalculationRegistry, normalized: CalculationRequest) -> CalculationPlan:
    """Validate every public instance before invoking any calculation factory."""
    if not isinstance(normalized, CalculationRequest):
        raise RequestInvalidError("A CalculationRequest is required")
    validated = []
    for instance in normalized.calculations:
        definition = registry.resolve(instance["calculation_id"])
        if not definition.supports_source(normalized.security_type, normalized.period, normalized.adjustment):
            raise CalculationUnsupportedError("Calculation does not support the requested period")
        parameters = definition.validate_parameters(instance["parameters"])
        validated.append((definition, parameters))

    context = (normalized.security_type, normalized.ts_code, normalized.period, normalized.adjustment)
    completed: dict[tuple, int] = {}
    visiting: set[tuple] = set()
    nodes: list[CalculationNode] = []

    def resolve_dependency(dependency: Dependency) -> int:
        upstream = registry.resolve_dependency(dependency.calculation_id, dependency.algorithm_version)
        if not upstream.supports_source(normalized.security_type, normalized.period, normalized.adjustment):
            raise CalculationUnsupportedError("Dependency does not support the requested period")
        if not isinstance(dependency.parameters, tuple):
            raise RequestInvalidError("Dependency parameters require immutable name/value pairs")
        try:
            parameter_mapping = dict(dependency.parameters)
        except (TypeError, ValueError) as exc:
            raise RequestInvalidError("Dependency parameters require name/value pairs") from exc
        if len(parameter_mapping) != len(dependency.parameters):
            raise RequestInvalidError("Dependency parameters contain duplicate names")
        return visit(upstream, upstream.validate_parameters(parameter_mapping), dependency.series_input)

    def visit(definition: CalculationDefinition, parameters: Parameters,
              series: SeriesInput | None = None) -> int:
        identity = (*context, definition.calculation_id, definition.algorithm_version, parameters, definition.initialization)
        declared_key = (*identity, series)
        if declared_key in visiting:
            raise RequestInvalidError("Calculation dependencies contain a cycle")
        visiting.add(declared_key)
        dependencies: dict[str, int] = {}
        input_key = None
        if series is not None:
            if series.producer is None:
                columns = definition.input_fields
            else:
                producer = resolve_dependency(series.producer)
                dependencies["_series"] = producer
                columns = {field.column_name for field in nodes[producer].definition.output_fields}
            if series.column not in columns:
                raise RequestInvalidError("Calculation series column is not declared by its source")
            input_key = (series.column, dependencies.get("_series"), series.centered, series.segment_periods)
        key = (*identity, input_key)
        if key in completed:
            visiting.remove(declared_key)
            return completed[key]
        calculation = registry._create(definition, parameters)
        declared = calculation.dependencies()
        if not isinstance(declared, tuple) or not all(isinstance(item, Dependency) for item in declared):
            raise RequestInvalidError("Calculation dependencies must be a tuple of Dependency objects")
        for dependency in declared:
            if (not isinstance(dependency.role, str) or not dependency.role
                    or dependency.role == "_series" or dependency.role in dependencies):
                raise RequestInvalidError("Each dependency role must be nonempty and unique within its parent")
            dependencies[dependency.role] = resolve_dependency(dependency)
        node_index = len(nodes)
        nodes.append(CalculationNode(node_index, definition, parameters, calculation, dependencies, series))
        visiting.remove(declared_key)
        completed[key] = node_index
        return node_index

    instances = tuple(
        (index, visit(definition, parameters))
        for index, (definition, parameters) in enumerate(validated)
    )
    return CalculationPlan(tuple(nodes), instances)
