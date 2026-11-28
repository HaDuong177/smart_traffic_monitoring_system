"""Per-track OCR consensus and canonical vehicle identity aggregation.

Each BoT-SORT ``track_id`` is treated as one physical-object hypothesis.  OCR
strings are grouped by exact normalized text and the string with the largest
sum of per-frame character confidence wins. Final confidence is the arithmetic
mean of character confidences for the winning frames.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
import math
from typing import Iterable, Literal, Mapping, Sequence

from .schemas import (
    AppearanceResult,
    BoundingBox,
    OCRObservation,
    PlateDetection,
    PlateResult,
    TrackDetection,
    TrackSpan,
)
from .plate_reader import VIETNAMESE_PLATE_PATTERN, is_valid_vietnamese_plate


PlateStatus = Literal["accepted", "unknown"]

_PLATE_VEHICLE_CLASSES = frozenset({"bus", "car", "motorcycle", "truck"})


def character_confidence(observation: OCRObservation) -> float:
    """Return one frame's bounded mean character confidence."""

    value = float(observation.mean_character_confidence)
    if not math.isfinite(value):
        return 0.0
    return min(1.0, max(0.0, value))


@dataclass(frozen=True, slots=True)
class TrackPlateDecision:
    """Current confidence-weighted consensus decision for one tracker ID."""

    track_id: int
    text: str
    status: PlateStatus
    confidence: float
    vehicle_class: str
    observation_count: int
    valid_format: bool
    span: TrackSpan


@dataclass(slots=True)
class _TrackState:
    detections: dict[int, TrackDetection] = field(default_factory=dict)
    # One OCR result per frame prevents duplicate inference from inflating votes.
    observations: dict[int, OCRObservation] = field(default_factory=dict)
    class_scores: dict[str, float] = field(default_factory=lambda: defaultdict(float))


@dataclass(frozen=True, slots=True)
class _TrackCandidate:
    decision: TrackPlateDecision
    observations: tuple[OCRObservation, ...]
    class_scores: dict[str, float]


class TemporalPlateAggregator:
    """Select the highest-confidence plate per track and merge known equal plates."""

    def __init__(
        self,
        *,
        min_character_confidence: float = 0.35,
        min_track_duration_seconds: float = 0.0,
    ) -> None:
        if not 0.0 <= min_character_confidence <= 1.0:
            raise ValueError("min_character_confidence must be between 0 and 1")
        self.min_character_confidence = float(min_character_confidence)
        self.min_track_duration_seconds = float(min_track_duration_seconds)
        self._tracks: dict[int, _TrackState] = {}

    @classmethod
    def from_config(cls, config: object) -> "TemporalPlateAggregator":
        return cls(
            min_character_confidence=float(
                getattr(config, "min_character_confidence")
            ),
            min_track_duration_seconds=float(
                getattr(config, "min_track_duration_seconds", 0.0)
            ),
        )

    def reset(self) -> None:
        self._tracks.clear()

    def add_track_detection(self, detection: TrackDetection) -> None:
        """Record span endpoints and confidence-weighted class evidence."""

        state = self._tracks.setdefault(detection.track_id, _TrackState())
        previous = state.detections.get(detection.frame_index)
        if previous is not None:
            state.class_scores[previous.class_name] -= float(previous.confidence)
            if state.class_scores[previous.class_name] <= 1e-12:
                state.class_scores.pop(previous.class_name, None)
        state.class_scores[detection.class_name] += float(detection.confidence)
        state.detections[detection.frame_index] = detection

        # Only endpoints are required for output timing. Class evidence is kept
        # separately, so this remains bounded for long videos.
        if len(state.detections) > 2:
            first_frame = min(state.detections)
            last_frame = max(state.detections)
            state.detections = {
                first_frame: state.detections[first_frame],
                last_frame: state.detections[last_frame],
            }

    def add_track_detections(self, detections: Iterable[TrackDetection]) -> None:
        for detection in detections:
            self.add_track_detection(detection)

    def add_observation(self, observation: OCRObservation) -> None:
        """Keep at most one OCR reading for a track/frame."""

        state = self._tracks.setdefault(observation.track_id, _TrackState())
        previous = state.observations.get(observation.frame_index)
        if previous is None:
            state.observations[observation.frame_index] = observation
            return

        new_key = (
            character_confidence(observation),
            bool(observation.valid_format),
            observation.normalized_text,
        )
        old_key = (
            character_confidence(previous),
            bool(previous.valid_format),
            previous.normalized_text,
        )
        if new_key > old_key:
            state.observations[observation.frame_index] = observation

    def add_observations(self, observations: Iterable[OCRObservation]) -> None:
        for observation in observations:
            self.add_observation(observation)

    def decision_for_track(self, track_id: int) -> TrackPlateDecision | None:
        state = self._tracks.get(track_id)
        if state is None:
            return None
        candidate = self._candidate_for_track(track_id, state)
        return candidate.decision if candidate is not None else None

    get_track_decision = decision_for_track
    current_decision = decision_for_track

    def track_span(self, track_id: int) -> TrackSpan | None:
        state = self._tracks.get(track_id)
        if state is None:
            return None
        candidate = self._candidate_for_track(track_id, state)
        return candidate.decision.span if candidate is not None else None

    def _track_duration_seconds(self, state: _TrackState) -> float:
        """Return the elapsed time (seconds) a track was alive."""
        if not state.detections:
            return 0.0
        timestamps = [d.timestamp_seconds for d in state.detections.values()]
        return max(timestamps) - min(timestamps)

    def finalize(self) -> list[PlateResult]:
        """Return one minimal-output source record per canonical vehicle.

        Accepted tracks with the exact same plate are treated as one vehicle only
        when their lifetimes do not overlap. This joins sequential tracker-ID
        fragments without collapsing two simultaneous vehicles. Unknown tracks
        are never merged.

        Tracks shorter than ``min_track_duration_seconds`` are silently dropped
        to eliminate fragmented detections from aggressive detectors.
        """

        accepted: dict[str, list[_TrackCandidate]] = defaultdict(list)
        unknown: list[_TrackCandidate] = []
        for track_id, state in self._tracks.items():
            # ---- Duration filter: skip short-lived tracks ----
            if self.min_track_duration_seconds > 0:
                duration = self._track_duration_seconds(state)
                if duration < self.min_track_duration_seconds:
                    continue
            # --------------------------------------------------
            candidate = self._candidate_for_track(track_id, state)
            if candidate is None:
                continue
            if candidate.decision.status == "accepted":
                accepted[candidate.decision.text].append(candidate)
            else:
                unknown.append(candidate)

        results = [
            self._result_for_candidates(group, status="accepted")
            for _, candidates in sorted(accepted.items())
            for group in self._partition_non_overlapping_candidates(candidates)
        ]
        results.extend(
            self._result_for_candidates([candidate], status="unknown")
            for candidate in unknown
        )
        return sorted(
            results,
            key=lambda result: (
                result.appearances[0].start_seconds,
                result.id,
            ),
        )

    @staticmethod
    def _partition_non_overlapping_candidates(
        candidates: Sequence[_TrackCandidate],
    ) -> list[list[_TrackCandidate]]:
        """Group same-text tracker fragments without overlapping lifetimes."""

        groups: list[list[_TrackCandidate]] = []
        ordered = sorted(
            candidates,
            key=lambda candidate: (
                candidate.decision.span.start_frame,
                candidate.decision.span.end_frame,
                candidate.decision.track_id,
            ),
        )
        for candidate in ordered:
            span = candidate.decision.span
            for group in groups:
                overlaps = any(
                    max(span.start_frame, existing.decision.span.start_frame)
                    <= min(span.end_frame, existing.decision.span.end_frame)
                    for existing in group
                )
                if not overlaps:
                    group.append(candidate)
                    break
            else:
                groups.append([candidate])
        return groups

    def _candidate_for_track(
        self, track_id: int, state: _TrackState
    ) -> _TrackCandidate | None:
        class_scores = self._class_scores(state)
        vehicle_class = self._winning_class(class_scores)
        if vehicle_class not in _PLATE_VEHICLE_CLASSES:
            return None

        grouped: dict[str, list[OCRObservation]] = defaultdict(list)
        for observation in state.observations.values():
            text = observation.normalized_text
            if text:
                grouped[text].append(observation)

        text = ""
        winning_observations: list[OCRObservation] = []
        confidence = 0.0
        valid_format = False
        first_read_frame = -1
        best_frame = -1

        if grouped:
            # When a valid registration exists, repeated partial readings must
            # not hide it. If none exists, keep the best partial as diagnostic
            # evidence but classify the final output as unknown.
            valid_grouped = {
                candidate_text: observations
                for candidate_text, observations in grouped.items()
                if is_valid_vietnamese_plate(candidate_text, vehicle_class=vehicle_class)
                and any(observation.valid_format for observation in observations)
            }
            candidate_groups = valid_grouped or grouped
            ranked: list[
                tuple[float, float, int, float, str, list[OCRObservation]]
            ] = []
            for candidate_text, observations in candidate_groups.items():
                confidences = [character_confidence(item) for item in observations]
                ranked.append(
                    (
                        sum(confidences),
                        sum(confidences) / len(confidences),
                        len(observations),
                        max(confidences),
                        candidate_text,
                        observations,
                    )
                )

            # Total confidence is the vote. Mean, count, best frame and text
            # provide deterministic tie-breaks in that order.
            _, confidence, _, _, text, winning_observations = min(
                ranked,
                key=lambda item: (
                    -item[0], -item[1], -item[2], -item[3], item[4]
                ),
            )
            valid_format = bool(
                is_valid_vietnamese_plate(text, vehicle_class=vehicle_class)
            ) and any(
                observation.valid_format for observation in winning_observations
            )
            first_read_frame = min(
                observation.frame_index for observation in winning_observations
            )
            best_frame = min(
                winning_observations,
                key=lambda observation: (
                    -character_confidence(observation),
                    observation.frame_index,
                ),
            ).frame_index

        status: PlateStatus = (
            "accepted"
            if valid_format and confidence >= self.min_character_confidence
            else "unknown"
        )
        fallback = tuple(winning_observations) or tuple(state.observations.values())
        span = self._build_span(
            track_id,
            state,
            vehicle_class=vehicle_class,
            class_confidence=self._class_confidence(class_scores, vehicle_class),
            first_read_frame=first_read_frame,
            best_frame=best_frame,
            fallback_observations=fallback,
        )
        if span is None:
            return None

        return _TrackCandidate(
            decision=TrackPlateDecision(
                track_id=track_id,
                text=text,
                status=status,
                confidence=confidence,
                vehicle_class=vehicle_class,
                observation_count=len(winning_observations),
                valid_format=valid_format,
                span=span,
            ),
            observations=tuple(winning_observations),
            class_scores=class_scores,
        )

    def _result_for_candidates(
        self,
        candidates: list[_TrackCandidate],
        *,
        status: PlateStatus,
    ) -> PlateResult:
        observations = [
            observation
            for candidate in candidates
            for observation in candidate.observations
        ]
        confidence = (
            sum(character_confidence(item) for item in observations) / len(observations)
            if observations
            else 0.0
        )
        class_scores: dict[str, float] = defaultdict(float)
        for candidate in candidates:
            for class_name, score in candidate.class_scores.items():
                class_scores[class_name] += score

        spans = [candidate.decision.span for candidate in candidates]
        first_read_frames = [span.first_read_frame for span in spans if span.first_read_frame >= 0]
        best_observation = min(
            observations,
            key=lambda observation: (
                -character_confidence(observation),
                observation.frame_index,
            ),
        ) if observations else None
        appearance = AppearanceResult(
            start_frame=min(span.start_frame for span in spans),
            end_frame=max(span.end_frame for span in spans),
            start_seconds=min(span.start_seconds for span in spans),
            end_seconds=max(span.end_seconds for span in spans),
            first_read_frame=min(first_read_frames) if first_read_frames else -1,
            best_frame=best_observation.frame_index if best_observation is not None else -1,
            track_ids=sorted(candidate.decision.track_id for candidate in candidates),
        )
        return PlateResult(
            id=min(candidate.decision.track_id for candidate in candidates),
            text=candidates[0].decision.text,
            status=status,
            confidence=confidence,
            vehicle_class=self._winning_class(dict(class_scores)),
            observation_count=len(observations),
            appearances=[appearance],
        )

    def _class_scores(self, state: _TrackState) -> dict[str, float]:
        scores: dict[str, float] = defaultdict(float)
        for class_name, score in state.class_scores.items():
            if class_name in _PLATE_VEHICLE_CLASSES:
                scores[class_name] += float(score)
        if not scores:
            for observation in state.observations.values():
                if observation.vehicle_class in _PLATE_VEHICLE_CLASSES:
                    scores[observation.vehicle_class] += float(
                        observation.vehicle_class_confidence
                    )
        return dict(scores)

    @staticmethod
    def _winning_class(scores: dict[str, float]) -> str:
        if not scores:
            return "unknown"
        return min(scores, key=lambda name: (-scores[name], name))

    @staticmethod
    def _class_confidence(scores: dict[str, float], winner: str) -> float:
        total = sum(max(0.0, score) for score in scores.values())
        if total <= 0.0:
            return 0.0
        return min(1.0, max(0.0, scores.get(winner, 0.0) / total))

    @staticmethod
    def _build_span(
        track_id: int,
        state: _TrackState,
        *,
        vehicle_class: str,
        class_confidence: float,
        first_read_frame: int,
        best_frame: int,
        fallback_observations: Iterable[OCRObservation],
    ) -> TrackSpan | None:
        if state.detections:
            detections = tuple(state.detections.values())
            start_frame = min(item.frame_index for item in detections)
            end_frame = max(item.frame_index for item in detections)
            start_seconds = min(item.timestamp_seconds for item in detections)
            end_seconds = max(item.timestamp_seconds for item in detections)
        else:
            observations = tuple(fallback_observations)
            if not observations:
                return None
            start_frame = min(item.frame_index for item in observations)
            end_frame = max(item.frame_index for item in observations)
            start_seconds = min(item.timestamp_seconds for item in observations)
            end_seconds = max(item.timestamp_seconds for item in observations)

        return TrackSpan(
            track_id=track_id,
            start_frame=start_frame,
            end_frame=end_frame,
            start_seconds=start_seconds,
            end_seconds=end_seconds,
            vehicle_class=vehicle_class,
            class_confidence=class_confidence,
            first_read_frame=first_read_frame,
            best_frame=best_frame,
        )


class PlateDetectionAggregator:
    """Aggregate plate detections per vehicle track without reading text."""

    def __init__(self) -> None:
        self._tracks: dict[int, _TrackState] = {}
        self._plates: dict[int, dict[int, PlateDetection]] = defaultdict(dict)

    def reset(self) -> None:
        self._tracks.clear()
        self._plates.clear()

    def add_track_detections(self, detections: Iterable[TrackDetection]) -> None:
        for detection in detections:
            state = self._tracks.setdefault(detection.track_id, _TrackState())
            state.class_scores[detection.class_name] += float(detection.confidence)
            state.detections[detection.frame_index] = detection
            if len(state.detections) > 2:
                first, last = min(state.detections), max(state.detections)
                state.detections = {first: state.detections[first], last: state.detections[last]}

    def add_observations(self, observations: Iterable[PlateDetection]) -> None:
        for observation in observations:
            previous = self._plates[observation.track_id].get(observation.frame_index)
            if previous is None or observation.confidence > previous.confidence:
                self._plates[observation.track_id][observation.frame_index] = observation

    def decision_for_track(self, track_id: int) -> TrackPlateDecision | None:
        result = self._result_for_track(track_id)
        if result is None:
            return None
        span = result.appearances[0]
        return TrackPlateDecision(
            track_id=track_id,
            text="DETECTED",
            status="accepted",
            confidence=result.confidence,
            vehicle_class=result.vehicle_class,
            observation_count=result.observation_count,
            valid_format=True,
            span=TrackSpan(
                track_id=track_id,
                start_frame=span.start_frame,
                end_frame=span.end_frame,
                start_seconds=span.start_seconds,
                end_seconds=span.end_seconds,
                vehicle_class=result.vehicle_class,
                class_confidence=1.0,
                first_read_frame=span.first_read_frame,
                best_frame=span.best_frame,
            ),
        )

    def finalize(self) -> list[PlateResult]:
        results = [self._result_for_track(track_id) for track_id in self._plates]
        return sorted(
            (result for result in results if result is not None),
            key=lambda result: (result.appearances[0].start_seconds, result.id),
        )

    def _result_for_track(self, track_id: int) -> PlateResult | None:
        observations = list(self._plates.get(track_id, {}).values())
        state = self._tracks.get(track_id)
        if not observations or state is None or not state.detections:
            return None
        detections = list(state.detections.values())
        class_scores = {
            name: score
            for name, score in state.class_scores.items()
            if name in _PLATE_VEHICLE_CLASSES
        }
        vehicle_class = TemporalPlateAggregator._winning_class(class_scores)
        best = min(observations, key=lambda item: (-item.confidence, item.frame_index))
        appearance = AppearanceResult(
            start_frame=min(item.frame_index for item in detections),
            end_frame=max(item.frame_index for item in detections),
            start_seconds=min(item.timestamp_seconds for item in detections),
            end_seconds=max(item.timestamp_seconds for item in detections),
            first_read_frame=min(item.frame_index for item in observations),
            best_frame=best.frame_index,
            track_ids=[track_id],
        )
        return PlateResult(
            id=track_id,
            text="DETECTED",
            status="accepted",
            confidence=sum(item.confidence for item in observations) / len(observations),
            vehicle_class=vehicle_class,
            observation_count=len(observations),
            appearances=[appearance],
        )


def interpolate_track_detections(
    frame_tracks: Mapping[int, Sequence[TrackDetection]],
    *,
    frame_timestamps: Mapping[int, float] | None = None,
) -> dict[int, list[TrackDetection]]:
    """Linearly fill tracker boxes between detector/tracker update frames.

    Existing detections are retained exactly. This is primarily used with
    ``runtime.frame_stride > 1`` so the render pass does not alternate between
    annotated and empty frames.
    """

    interpolated = {
        frame_index: list(tracks) for frame_index, tracks in frame_tracks.items()
    }
    frames_by_track: dict[int, dict[int, TrackDetection]] = defaultdict(dict)
    for frame_index, tracks in frame_tracks.items():
        for track in tracks:
            frames_by_track[track.track_id][frame_index] = track

    available_frames = set(frame_tracks)
    for track_id, detections in frames_by_track.items():
        observed_frames = sorted(detections)
        for left_frame, right_frame in zip(observed_frames, observed_frames[1:]):
            if right_frame <= left_frame + 1:
                continue
            left = detections[left_frame]
            right = detections[right_frame]
            for frame_index in range(left_frame + 1, right_frame):
                if frame_index not in available_frames:
                    continue
                if any(
                    item.track_id == track_id
                    for item in interpolated.get(frame_index, ())
                ):
                    continue
                alpha = (frame_index - left_frame) / (right_frame - left_frame)

                def lerp(start: float, end: float) -> float:
                    return start + alpha * (end - start)

                nearest = left if alpha <= 0.5 else right
                timestamp = (
                    float(frame_timestamps[frame_index])
                    if frame_timestamps is not None and frame_index in frame_timestamps
                    else lerp(left.timestamp_seconds, right.timestamp_seconds)
                )
                interpolated.setdefault(frame_index, []).append(
                    TrackDetection(
                        track_id=track_id,
                        class_id=nearest.class_id,
                        class_name=nearest.class_name,
                        confidence=lerp(left.confidence, right.confidence),
                        bbox=BoundingBox(
                            x1=lerp(left.bbox.x1, right.bbox.x1),
                            y1=lerp(left.bbox.y1, right.bbox.y1),
                            x2=lerp(left.bbox.x2, right.bbox.x2),
                            y2=lerp(left.bbox.y2, right.bbox.y2),
                            score=lerp(left.bbox.score, right.bbox.score),
                        ),
                        frame_index=frame_index,
                        timestamp_seconds=timestamp,
                    )
                )

    for tracks in interpolated.values():
        tracks.sort(key=lambda track: track.track_id)
    return interpolated


def interpolate_plate_observations(
    frame_tracks: Mapping[int, Sequence[TrackDetection]],
    frame_observations: Mapping[int, Sequence[OCRObservation | PlateDetection]],
    *,
    canonical_decisions: Mapping[int, Any] | None = None,
) -> dict[int, list[Any]]:
    """Fill plate boxes over a complete vehicle trajectory.

    Plate coordinates are represented relative to the vehicle box and linearly
    interpolated between observations. Frames before/after the observed range
    use the nearest endpoint, allowing a canonical OCR result to be rendered
    over the track's complete known lifetime.
    """
    vehicle_track_map: dict[int, dict[int, TrackDetection]] = defaultdict(dict)
    for frame_idx, tracks in frame_tracks.items():
        for t in tracks:
            vehicle_track_map[t.track_id][frame_idx] = t

    plate_obs_map: dict[int, dict[int, Any]] = defaultdict(dict)
    for frame_idx, obs_list in frame_observations.items():
        for obs in obs_list:
            plate_obs_map[obs.track_id][frame_idx] = obs

    interpolated_frame_obs: dict[int, list[Any]] = {
        frame_idx: list(obs_list) for frame_idx, obs_list in frame_observations.items()
    }

    for track_id, v_frames_dict in vehicle_track_map.items():
        p_frames_dict = plate_obs_map.get(track_id, {})
        if not p_frames_dict:
            continue

        relative_by_frame: dict[int, tuple[float, float, float, float]] = {}

        for f_idx, obs in p_frames_dict.items():
            v_det = v_frames_dict.get(f_idx)
            if v_det is None or v_det.bbox.width <= 0 or v_det.bbox.height <= 0:
                continue
            p_box = obs.plate_bbox
            rx1 = (p_box.x1 - v_det.bbox.x1) / v_det.bbox.width
            ry1 = (p_box.y1 - v_det.bbox.y1) / v_det.bbox.height
            rx2 = (p_box.x2 - v_det.bbox.x1) / v_det.bbox.width
            ry2 = (p_box.y2 - v_det.bbox.y1) / v_det.bbox.height
            relative_by_frame[f_idx] = (rx1, ry1, rx2, ry2)

        if not relative_by_frame:
            continue

        reference_frames = sorted(relative_by_frame)
        first_obs_frame = reference_frames[0]

        decision = (canonical_decisions or {}).get(track_id)
        text = getattr(decision, "text", "") or getattr(p_frames_dict[first_obs_frame], "normalized_text", "")
        status = getattr(decision, "status", "accepted" if text else "unknown")
        sample_obs = p_frames_dict[first_obs_frame]

        for f_idx, v_det in sorted(v_frames_dict.items()):
            if f_idx in p_frames_dict:
                continue

            insertion = bisect_left(reference_frames, f_idx)
            if insertion == 0:
                relative_coords = relative_by_frame[reference_frames[0]]
            elif insertion == len(reference_frames):
                relative_coords = relative_by_frame[reference_frames[-1]]
            else:
                left_frame = reference_frames[insertion - 1]
                right_frame = reference_frames[insertion]
                alpha = (f_idx - left_frame) / (right_frame - left_frame)
                left_coords = relative_by_frame[left_frame]
                right_coords = relative_by_frame[right_frame]
                relative_coords = tuple(
                    start + alpha * (end - start)
                    for start, end in zip(left_coords, right_coords, strict=True)
                )

            rx1, ry1, rx2, ry2 = relative_coords
            px1 = v_det.bbox.x1 + rx1 * v_det.bbox.width
            py1 = v_det.bbox.y1 + ry1 * v_det.bbox.height
            px2 = v_det.bbox.x1 + rx2 * v_det.bbox.width
            py2 = v_det.bbox.y1 + ry2 * v_det.bbox.height
            interp_box = BoundingBox(x1=px1, y1=py1, x2=px2, y2=py2, score=0.5)

            if isinstance(sample_obs, OCRObservation):
                interp_obs = OCRObservation(
                    track_id=track_id,
                    frame_index=f_idx,
                    timestamp_seconds=v_det.timestamp_seconds,
                    raw_text=text,
                    normalized_text=text,
                    plate_confidence=0.5,
                    mean_character_confidence=0.5,
                    quality_score=0.5,
                    vehicle_class=v_det.class_name,
                    vehicle_class_confidence=v_det.confidence,
                    plate_bbox=interp_box,
                    valid_format=True if status == "accepted" else False,
                )
            else:
                interp_obs = PlateDetection(
                    track_id=track_id,
                    frame_index=f_idx,
                    timestamp_seconds=v_det.timestamp_seconds,
                    confidence=0.5,
                    vehicle_class=v_det.class_name,
                    vehicle_class_confidence=v_det.confidence,
                    plate_bbox=interp_box,
                )

            interpolated_frame_obs.setdefault(f_idx, []).append(interp_obs)

    return interpolated_frame_obs


__all__ = [
    "PlateStatus",
    "PlateDetectionAggregator",
    "TemporalPlateAggregator",
    "TrackPlateDecision",
    "character_confidence",
    "interpolate_plate_observations",
    "interpolate_track_detections",
]
