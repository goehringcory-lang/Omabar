#!/usr/bin/env python3
"""Build Omabar's Bar.qml from Omarchy's built-in bar.

Omabar is the stock Omarchy bar engine (so every built-in widget, panel,
drag-and-drop and theme hook keeps working) drawn as a floating glass pill.
This script reads `$OMARCHY_PATH/shell/plugins/bar/{Bar.qml,BarModel.js}`,
applies a handful of small, anchored edits, and writes OmabarEngine.qml and
BarModel.js to the output directory. bin/omabar-setup runs it against the
Omarchy installed on the machine, into engine/, which Bar.qml loads. Each edit must match exactly
once, so an Omarchy update that moves the code fails loudly instead of
producing a half-patched bar.

    tools/omabar-patch.py <omarchy bar dir> <output dir>
"""
import pathlib
import shutil
import sys

PATCHES = [
    (
        "pill size and spacing",
        "  readonly property int barSize: vertical ? Style.bar.sizeVertical : Style.bar.sizeHorizontal\n",
        """  readonly property int barSize: vertical ? Math.max(Style.bar.sizeVertical, Style.space(34)) : Math.max(Style.bar.sizeHorizontal, Style.space(34))

  // ── Omabar ─────────────────────────────────────────────────────────────
  // The bar floats as a glass pill. omabarGap is the space between the pill and
  // the screen edge it hangs from; omabarInset is its distance from the two
  // side edges, lined up with the outer edge of tiled windows (Hyprland's
  // gaps_out, which Style.gapsOut holds half of). Toasts and panels clear the
  // pill (screenBarSizes). Tiled windows add Hyprland's gaps_out below the
  // reserved zone, so omabarTuck hands half of that back and the pill sits
  // snug above the windows. It is never more than gaps_out, so windows can't
  // slide under the pill, even with window gaps toggled off.
  readonly property int omabarGap: Style.space(3)
  readonly property int omabarInset: Math.max(Style.space(4), Style.gapsOut * 2)
  readonly property int omabarTuck: Style.gapsOut
  // Light themes get a whiter sheen, dark themes a quieter one.
  readonly property bool omabarLightTheme: (0.2126 * background.r + 0.7152 * background.g + 0.0722 * background.b) > 0.55

  // Focus mode (modules/OmabarFocusController.qml): one for the whole bar,
  // on every monitor, which Omabar's modules reach as bar.omabarFocus. While
  // it runs, every widget but these folds away (ModuleSlot.omabarFolded); a
  // widget that needs to be seen (a battery running out) says so with
  // omabarUrgent and stays.
  readonly property var omabarFocus: omabarFocusController
  readonly property bool omabarSlim: omabarFocusController.slim
  readonly property var omabarFocusKeeps: ["omabar-menu", "omabar-workspaces", "omabar-clock", "omabar-focus",
    "omarchy.menu", "omarchy.workspaces", "omarchy.clock"]
  function omabarFoldsInFocus(slot) {
    if (!omabarSlim || !slot || slot.region === "tray") return false
    if (omabarFocusKeeps.indexOf(String(slot.moduleName)) !== -1) return false
    var item = slot.activeItem
    return !(item && item.omabarUrgent === true)
  }
  OmabarModules.OmabarFocusController { id: omabarFocusController; bar: root }
""",
    ),
    (
        "Omabar's modules, for Focus mode",
        'import "BarModel.js" as BarModel\n',
        'import "BarModel.js" as BarModel\nimport "../modules" as OmabarModules\n',
    ),
    (
        "published thickness includes the float gap",
        "    for (var i = 0; i < screens.length; i++) sizes[screens[i].name] = root.thicknessFor(screens[i])\n",
        "    for (var i = 0; i < screens.length; i++) sizes[screens[i].name] = root.thicknessFor(screens[i]) + root.omabarGap\n",
    ),
    (
        "reserve room for the gap",
        "    exclusiveZone: surfaceThickness\n",
        "    exclusiveZone: Math.max(0, surfaceThickness - root.omabarTuck)\n",
    ),
    (
        "the surface is the pill plus the float gap",
        "    readonly property int thickness: root.thicknessFor(screen)\n",
        """    // Omabar: the surface holds the pill and the gap it floats off the edge
    // by; stripThickness is the pill itself.
    readonly property int stripThickness: root.thicknessFor(screen)
    readonly property int thickness: stripThickness + root.omabarGap
""",
    ),
    (
        "float the strip off the edge",
        """      x: root.position === "right" ? parent.width - barWindow.thickness : 0
      y: root.position === "bottom" ? parent.height - barWindow.thickness : 0
      width: root.vertical ? barWindow.thickness : parent.width
      height: root.vertical ? parent.height : barWindow.thickness
""",
        """      x: root.vertical ? (root.position === "right" ? parent.width - barWindow.stripThickness - root.omabarGap : root.omabarGap) : root.omabarInset
      y: root.vertical ? root.omabarInset : (root.position === "bottom" ? parent.height - barWindow.stripThickness - root.omabarGap : root.omabarGap)
      width: root.vertical ? barWindow.stripThickness : Math.max(0, parent.width - root.omabarInset * 2)
      height: root.vertical ? Math.max(0, parent.height - root.omabarInset * 2) : barWindow.stripThickness
""",
    ),
    (
        "glass pill surface",
        """      Rectangle {
        anchors.fill: parent
        color: root.transparent ? "transparent" : (root.glassy ? root.glassBackground : root.background)
      }
""",
        """      // Omabar: a flattened glass oval. Every color comes from the active
      // theme, so it follows theme switches with the rest of the shell.
      Item {
        id: omabarPill
        anchors.fill: parent

        readonly property real radius: Math.min(width, height) / 2
        // Opaque, glassy and clear map to how much of the theme background
        // fills the glass; Hyprland blurs what is behind a glassy bar.
        property real fillAlpha: root.transparent ? 0.0 : (root.glassy ? 0.48 : 0.9)
        // The rim, sheen, shadow and accent lip fade with the glass, so a
        // clear bar is truly clear and switching styles never pops.
        property real chrome: root.transparent ? 0.0 : 1.0
        readonly property color edge: root.omabarLightTheme ? Qt.rgba(0, 0, 0, 0.10 * chrome) : Qt.rgba(1, 1, 1, 0.10 * chrome)
        Behavior on fillAlpha { NumberAnimation { duration: Style.duration(250); easing.type: Easing.OutCubic } }
        Behavior on chrome { NumberAnimation { duration: Style.duration(250); easing.type: Easing.OutCubic } }

        RectangularShadow {
          anchors.fill: glass
          radius: glass.radius
          offset.y: Style.space(3)
          blur: Style.space(16)
          spread: -Style.space(2)
          visible: omabarPill.chrome > 0
          color: Qt.rgba(0, 0, 0, (root.omabarLightTheme ? 0.14 : 0.32) * omabarPill.chrome)
        }

        Rectangle {
          id: glass
          anchors.fill: parent
          radius: omabarPill.radius
          color: Qt.rgba(root.background.r, root.background.g, root.background.b, omabarPill.fillAlpha)
          border.width: 1
          border.color: omabarPill.edge
        }

        // A soft sheen across the top half (the leading edge of a vertical
        // bar), like light on curved glass.
        Rectangle {
          anchors.fill: parent
          anchors.margins: 1
          radius: Math.max(0, omabarPill.radius - 1)
          visible: omabarPill.chrome > 0
          opacity: omabarPill.chrome
          gradient: Gradient {
            orientation: root.vertical ? Gradient.Horizontal : Gradient.Vertical
            GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, root.omabarLightTheme ? 0.45 : 0.09) }
            GradientStop { position: 0.48; color: Qt.rgba(1, 1, 1, root.omabarLightTheme ? 0.10 : 0.02) }
            GradientStop { position: 1.0; color: Qt.rgba(1, 1, 1, 0.0) }
          }
        }

        // A hairline of accent light along the bottom lip.
        Rectangle {
          anchors.horizontalCenter: parent.horizontalCenter
          anchors.bottom: parent.bottom
          anchors.bottomMargin: 1
          visible: !root.vertical && omabarPill.chrome > 0
          opacity: omabarPill.chrome
          width: parent.width * 0.42
          height: 1
          gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 0.5; color: Qt.rgba(Commons.Color.accent.r, Commons.Color.accent.g, Commons.Color.accent.b, 0.35) }
            GradientStop { position: 1.0; color: "transparent" }
          }
        }
      }
""",
    ),
    (
        "Focus mode folds a widget away",
        """    readonly property real alongLength: removalPending ? 0 : dragSource
      ? (root.barDragLengths[root.barDragHome] || 0)
      : (root.vertical ? widgetHeight : widgetWidth)
""",
        """    readonly property real alongLength: removalPending ? 0 : dragSource
      ? (root.barDragLengths[root.barDragHome] || 0)
      : (root.vertical ? widgetHeight : widgetWidth) * omabarFold

    // Omabar Focus mode: the widget fades, then its room closes; on the way
    // back the room opens, then it fades in. One short animation each way,
    // none at all when the bar starts up already in Focus mode.
    readonly property bool omabarFolded: root.omabarFoldsInFocus(slot)
    property real omabarFold: 1
    property real omabarFade: 1
    // A slot made while Focus mode is already on (a monitor plugged in, the
    // layout reloaded) starts folded rather than folding in front of you.
    property bool omabarSettled: false
    states: State {
      name: "omabarFolded"
      when: slot.omabarFolded
      PropertyChanges { target: slot; omabarFold: 0; omabarFade: 0 }
    }
    transitions: [
      Transition {
        to: "omabarFolded"
        enabled: root.omabarFocus.ready && slot.omabarSettled
        SequentialAnimation {
          NumberAnimation { target: slot; property: "omabarFade"; duration: Style.duration(120); easing.type: Easing.OutCubic }
          NumberAnimation { target: slot; property: "omabarFold"; duration: Style.duration(320); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut }
        }
      },
      Transition {
        from: "omabarFolded"
        enabled: root.omabarFocus.ready && slot.omabarSettled
        SequentialAnimation {
          NumberAnimation { target: slot; property: "omabarFold"; duration: Style.duration(320); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut }
          NumberAnimation { target: slot; property: "omabarFade"; duration: Style.duration(180); easing.type: Easing.OutCubic }
        }
      }
    ]
""",
    ),
    (
        "a new slot settles before it may animate a fold",
        """    Component.onCompleted: {
      if (pool) pool.claim(slot)
      root.registerModuleSlot(slot)
    }
""",
        """    Component.onCompleted: {
      if (pool) pool.claim(slot)
      root.registerModuleSlot(slot)
      Qt.callLater(function() { if (slot) slot.omabarSettled = true })
    }
""",
    ),
    (
        "a folding widget is clipped to its room",
        "      clip: slot.dragSource || slot.removalPending\n",
        "      clip: slot.dragSource || slot.removalPending || slot.omabarFold < 1\n",
    ),
    (
        "a folded widget fades and takes no clicks",
        """        id: holder
        anchors.centerIn: parent
""",
        """        id: holder
        anchors.centerIn: parent
        opacity: slot.omabarFade
        // Still visible while its room closes: the slot's width is read from
        // the widget only while it shows.
        visible: slot.omabarFade > 0 || slot.omabarFold > 0
""",
    ),
    (
        "keep left widgets clear of the rounded end",
        "          anchors.leftMargin: Style.space(8)\n",
        "          anchors.leftMargin: Math.round(root.barSize * 0.42)\n",
    ),
    (
        "keep right widgets clear of the rounded end",
        "          anchors.rightMargin: Style.space(8)\n",
        "          anchors.rightMargin: Math.round(root.barSize * 0.42)\n",
    ),
    (
        "vertical: top end",
        "          anchors.topMargin: Style.space(8)\n",
        "          anchors.topMargin: Math.round(root.barSize * 0.42)\n",
    ),
    (
        "vertical: bottom end",
        "          anchors.bottomMargin: Style.space(8)\n",
        "          anchors.bottomMargin: Math.round(root.barSize * 0.42)\n",
    ),
    (
        "Omabar's own modules get the bar itself",
        # Custom modules normally get a sandboxed PluginBarApi, which can't see
        # the bar's widgets. Omabar's drawer must, to open the panels of the
        # widgets it holds, so modules shipped in this plugin get the bar.
        """      if ("bar" in target) target.bar = firstParty
        ? root : root.pluginBarApiFor(pluginApiId, moduleName, registered)
""",
        """      var omabarOwn = qmlCustom && String(entry && entry.source || "").indexOf("/goehringcory.omabar/modules/") !== -1
      if ("bar" in target) target.bar = (firstParty || omabarOwn)
        ? root : root.pluginBarApiFor(pluginApiId, moduleName, registered)
""",
    ),
]

HEADER = """// Omabar — generated by tools/omabar-patch.py from Omarchy's built-in bar
// (shell/plugins/bar/Bar.qml, MIT, Copyright (c) David Heinemeier Hansson).
// Do not edit by hand: change tools/omabar-patch.py and run bin/omabar-setup.
"""


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    src = pathlib.Path(sys.argv[1])
    out = pathlib.Path(sys.argv[2])
    text = (src / "Bar.qml").read_text(encoding="utf-8")
    failed = []
    for name, old, new in PATCHES:
        count = text.count(old)
        if count != 1:
            failed.append(f"  {name}: expected 1 match, found {count}")
            continue
        text = text.replace(old, new)
    if failed:
        print("omabar-patch: this Omarchy bar has changed; patches need updating:", file=sys.stderr)
        print("\n".join(failed), file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    (out / "OmabarEngine.qml").write_text(HEADER + text, encoding="utf-8")
    shutil.copyfile(src / "BarModel.js", out / "BarModel.js")
    print(f"omabar-patch: wrote {out / 'OmabarEngine.qml'} ({len(PATCHES)} edits)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
