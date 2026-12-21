"""The Gestures, Effects and Sounds tabs."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..core import Core
from ..effects.registry import EffectSpec
from ..packs.loader import Binding
from ..vision.gestures import GESTURES, Gesture
from . import widgets as W
from .i18n import language, t


def _effect_items(core: Core) -> list[tuple[str, object]]:
    lang = language()
    items: list[tuple[str, object]] = [(t("— нет эффекта —", "— no effect —"), None)]
    items += [(f"{s.icon}  {s.title(lang)}", s.id) for s in sorted(core.packs.effects, key=lambda s: s.id)]
    return items


def _sound_items(core: Core) -> list[tuple[str, object]]:
    lang = language()
    items: list[tuple[str, object]] = [(t("— без звука —", "— no sound —"), None)]
    items += [(f"{s.icon}  {s.title(lang)}", s.id) for s in core.packs.sounds.values()]
    return items


class GestureRow(QWidget):
    """One gesture: what effect it plays (with its options), what sound, and a test button."""

    def __init__(self, core: Core, gesture: Gesture, page: GesturesPage) -> None:
        super().__init__()
        self.core, self.gesture, self.page = core, gesture, page
        binding = core.bindings().get(gesture.id) or Binding()
        self.params = dict(binding.params)

        title = W.label(f"{gesture.icon}  {gesture.title(language())}", "title")
        test = W.button("▶", lambda: core.fire(gesture.id), tip=t("Проверить", "Try it"))
        test.setFixedWidth(36)
        self.effect = W.combo(_effect_items(core), binding.effect, lambda _v: self._effect_changed())
        self.sound = W.combo(_sound_items(core), binding.sound, lambda _v: self._save())
        self.options = QWidget()
        self.options_layout = QHBoxLayout(self.options)
        self.options_layout.setContentsMargins(0, 0, 0, 0)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setSpacing(6)
        lay.addWidget(W.row(title, test))
        choices = QHBoxLayout()
        choices.setSpacing(6)
        choices.addWidget(self.effect, 3)
        choices.addWidget(self.sound, 2)
        lay.addLayout(choices)
        lay.addWidget(self.options)
        self._build_options()

    def _spec(self) -> EffectSpec | None:
        effect = self.effect.currentData()
        return self.core.packs.effects.get(effect) if effect else None

    def _build_options(self) -> None:
        W.clear_layout(self.options_layout)
        spec = self._spec()
        shown = False
        for param in spec.params if spec else ():
            value = self.params.get(param.name, param.default)
            name = param.name
            if param.type == "emoji":
                edit = QLineEdit(str(value))
                edit.setMaxLength(16)
                edit.setFixedWidth(90)
                edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
                edit.setToolTip(t("Любой эмодзи (Win + . или Ctrl+.)", "Any emoji (Win + . or Ctrl+.)"))
                edit.editingFinished.connect(partial(self._emoji_edited, name, edit))
                self.options_layout.addWidget(edit)
                shown = True
            elif param.type == "choice":
                box = W.combo([(c, c) for c in param.choices], value, partial(self._set_param, name))
                self.options_layout.addWidget(box)
                shown = True
        self.options_layout.addStretch(1)
        self.options.setVisible(shown)

    def _emoji_edited(self, name: str, edit: QLineEdit) -> None:
        self._set_param(name, edit.text().strip())

    def _set_param(self, name: str, value: object) -> None:
        if value in ("", None):
            return
        self.params[name] = value
        self._save()

    def _effect_changed(self) -> None:
        spec = self._spec()
        self.params = spec.defaults() if spec else {}
        self._build_options()
        self._save()

    def _save(self) -> None:
        binding = Binding(self.effect.currentData(), dict(self.params), self.sound.currentData())
        self.page.set_binding(self.gesture.id, binding)


class GesturesPage(QWidget):
    def __init__(self, core: Core) -> None:
        super().__init__()
        self.core = core
        self.content, self.lay = W.page()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(W.scroll(self.content))
        self.reload()

    def reload(self) -> None:
        W.clear_layout(self.lay)
        profile = self.core.settings.profile
        hint = t(
            f"Профиль «{profile.title('ru')}». Держи жест полсекунды, ▶ — проверить без камеры.",
            f"Profile “{profile.title('en')}”. Hold a gesture for half a second; ▶ tries it out.",
        )
        self.lay.addWidget(W.label(hint, "muted", wrap=True))
        reset = W.button(t("Вернуть как было", "Reset to defaults"), self._reset)
        self.lay.addWidget(W.row(W.label(""), reset))
        for gesture in GESTURES:
            self.lay.addWidget(GestureRow(self.core, gesture, self))
        self.lay.addStretch(1)

    def set_binding(self, gesture: str, binding: Binding) -> None:
        profile = self.core.settings.profile
        if profile.bindings is None:  # first edit: start from what the packs suggest
            profile.bindings = dict(self.core.packs.default_bindings())
        if binding.empty:
            profile.bindings.pop(gesture, None)
        else:
            profile.bindings[gesture] = binding
        self.core.save()

    def _reset(self) -> None:
        self.core.settings.profile.bindings = None
        self.core.save()
        self.reload()


def _tiles(items: Sequence[tuple[str, str]], on_click: Callable[[str], object], columns: int = 3) -> QWidget:
    w = QWidget()
    grid = QGridLayout(w)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(8)
    for i, (text, value) in enumerate(items):
        b = W.button(text, partial(on_click, value), name="tile")
        b.setMinimumHeight(64)
        grid.addWidget(b, i // columns, i % columns)
    return w


class EffectsPage(QWidget):
    def __init__(self, core: Core) -> None:
        super().__init__()
        content, lay = W.page()
        lay.addWidget(
            W.label(
                t("Нажми, чтобы показать эффект прямо сейчас.", "Click to play an effect now."),
                "muted",
                wrap=True,
            )
        )
        lang = language()
        by_category: dict[str, list[EffectSpec]] = {}
        for spec in core.packs.effects:
            by_category.setdefault(spec.category, []).append(spec)
        names = {"reactions": t("Реакции", "Reactions"), "fun": t("Приколы", "Fun")}
        for category, specs in by_category.items():
            lay.addWidget(W.section(names.get(category, category)))
            items = [(f"{s.icon}\n{s.title(lang)}", s.id) for s in specs]
            lay.addWidget(_tiles(items, core.trigger))
        lay.addWidget(W.section(t("Управление", "Control")))
        lay.addWidget(W.button(t("Убрать все эффекты", "Clear all effects"), core.pipeline.clear))
        lay.addStretch(1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(W.scroll(content))


class SoundsPage(QWidget):
    def __init__(self, core: Core) -> None:
        super().__init__()
        self.core = core
        content, lay = W.page()
        lay.addWidget(
            W.label(
                t(
                    "Звуки идут в «GestureCam Mic» поверх твоего голоса.",
                    "Sounds go into “GestureCam Mic” over your voice.",
                ),
                "muted",
                wrap=True,
            )
        )
        lang = language()
        items = [(f"{s.icon}\n{s.title(lang)}", s.id) for s in core.packs.sounds.values()]
        lay.addWidget(_tiles(items, core.play))
        lay.addWidget(W.section(t("Громкость", "Volume")))
        lay.addWidget(
            W.Slider(
                0,
                1.5,
                core.audio.settings.sound_volume,
                lambda v: core.configure_audio(sound_volume=v),
                fmt=lambda v: f"{v * 100:.0f}%",
            )
        )
        lay.addWidget(W.button(t("Остановить звуки", "Stop sounds"), core.audio.stop_sounds))
        lay.addStretch(1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(W.scroll(content))
