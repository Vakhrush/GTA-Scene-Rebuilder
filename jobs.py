"""One cooperative job per Blender session. No bpy calls from worker threads."""
from time import perf_counter
import traceback

import bpy

from .common import notify, debug

active = None


def redraw(context):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type in {"VIEW_3D", "PREFERENCES"}:
                area.tag_redraw()


def draw_progress(layout):
    if active:
        fraction, message = active.progress
        layout.progress(factor=fraction, text=message)
        layout.label(text="Esc to stop after current step", icon="TIME")


class Job:
    changed = False
    interactive = False
    progress = (0.0, "Starting")

    def invoke(self, context, event):
        self.interactive = True
        if hasattr(self, "directory"):
            context.window_manager.fileselect_add(self)
            return {"RUNNING_MODAL"}
        return self.execute(context)

    def execute(self, context):
        global active
        if active:
            self.report({"WARNING"}, "Another Scene Rebuilder operation is running")
            return {"CANCELLED"}
        self.changed = False
        self.progress = (0.0, "Starting")
        self.task = self.run(context)
        self.scene = context.scene
        self.wm = context.window_manager
        self.timer = None
        active = self
        if self.interactive and not bpy.app.background:
            self.timer = self.wm.event_timer_add(0.02, window=context.window)
            self.wm.progress_begin(0, 100)
            self.wm.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        return self.advance(context, float("inf"))

    def modal(self, context, event):
        if event.type == "ESC" or context.scene != self.scene:
            return self.finish(context, "Stopped", True)
        if event.type == "TIMER":
            return self.advance(context, perf_counter() + 0.025)
        return {"RUNNING_MODAL"}

    def advance(self, context, deadline):
        try:
            while True:
                self.progress = next(self.task)
                if self.timer is not None and (getattr(self, "poll_process", False) or perf_counter() >= deadline):
                    self.wm.progress_update(round(self.progress[0] * 100))
                    redraw(context)
                    return {"RUNNING_MODAL"}
        except StopIteration as done:
            return self.finish(context, done.value or "Finished")
        except ValueError as exc:
            return self.finish(context, str(exc), True)
        except Exception as exc:
            debug("errors", traceback.format_exc())
            return self.finish(context, str(exc), True)

    def finish(self, context, message, stopped=False):
        global active
        active = None
        if self.timer is not None:
            self.wm.event_timer_remove(self.timer)
            self.timer = None
            self.wm.progress_end()
        self.task.close()
        if stopped and self.changed:
            message += " · Ctrl+Z to undo completed changes"
        redraw(context)
        if stopped:
            self.report({'WARNING'}, message)
        else:
            notify(self, message)
        # Blender only creates the undo step for FINISHED.
        return {"CANCELLED"} if stopped and not self.changed else {"FINISHED"}

    def cancel(self, context):
        if active is self:
            self.finish(context, "Stopped", True)
