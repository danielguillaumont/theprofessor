"""Typed exceptions raised across The Professor.

Library code raises subclasses of :class:`ProfessorError`; callers can catch the base class.
"""


class ProfessorError(Exception):
    """Base class for every error raised by The Professor."""


class GraphError(ProfessorError):
    """The graph is malformed or an operation referenced an unknown node or edge."""


class IngestError(ProfessorError):
    """An input file could not be parsed into the graph model."""


class CostCardError(ProfessorError):
    """A cost card is missing, invalid, or fails schema validation."""


class ScenarioError(ProfessorError):
    """A scenario definition is invalid or cannot be generated."""


class SolverError(ProfessorError):
    """A solver failed, timed out, or was given an infeasible model."""


class VetoError(ProfessorError):
    """A veto referenced an unknown edge or conflicts with the current plan."""


class DetectionError(ProfessorError):
    """A Sigma rule or its log samples are invalid, or a rule cannot be compiled."""


class ExportError(ProfessorError):
    """A plan cannot be exported."""
