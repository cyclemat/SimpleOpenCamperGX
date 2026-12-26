/*
** Simple Open Camper – GX-App: eine Kachel im S.O.C.-Stil (wie am Panel): Symbol oben links, grosser Wert, Name,
** graue Unterzeile; Fuellstand als farbiger Hintergrund von unten; eingeschaltet = Bernstein; nicht erreichbar oder
** gesperrt = 50 % Deckkraft. Optional zwei Knoepfe oben rechts (−/+ bzw. ‹/›), damit Wert und Name die volle Breite haben.
** Editor-Modus (editing): nichts schalten – ‹ › verschiebt die Kachel, Tippen oeffnet ihre Einstellungen.
*/

import QtQuick
import Victron.GuiPlugins

Rectangle {
	id: tile

	property url icon
	property string value
	property string tileName            // Name vom Panel
	// eigener Name am GX (Editor), leer = Name vom Panel
	readonly property string customName: page && key.length ? (page.opt(key).n || "") : ""
	readonly property string shownName: customName.length ? customName : tileName
	property string sub
	property real fill: -1              // 0..1 = Fuellstand von unten, < 0 = keiner
	property color fillColor: "#3C8DFF"
	property bool active: false         // eingeschaltet
	property bool dim: false            // nicht erreichbar / gesperrt
	property bool warn: false           // Wert in Rot
	property bool tappable: false
	property string leftText: ""        // Knoepfe; leer = keiner
	property string rightText: ""
	// Anordnung: die Kachel meldet sich mit ihrem Schluessel bei der Seite an; Platz und Sichtbarkeit kommen von dort
	property var page: null
	property string key: ""             // leer = nicht zeigen (fremdes Geraet, noch keine Daten)
	property string defTab: ""          // Reiter laut Panel
	property string sortKey: tileName   // Reihenfolge ab Werk
	property string regKey: ""
	readonly property int idx: page && key.length ? page.curKeys.indexOf(key) : -1
	readonly property bool editing: page ? page.edit : false
	readonly property bool hiddenTile: page && key.length ? page.isHidden(key) : false

	function sync() {
		if (!page) return
		if (regKey.length && regKey !== key) page.unreg(regKey)
		regKey = key
		if (key.length) page.reg(key, defTab, tileName, sortKey)
	}
	onKeyChanged: sync()
	onSortKeyChanged: sync()
	onDefTabChanged: sync()
	onTileNameChanged: sync()
	onPageChanged: sync()
	Component.onCompleted: sync()
	Component.onDestruction: { if (page && regKey.length) { try { page.unreg(regKey) } catch (e) {} } }

	visible: idx >= 0
	x: page && idx >= 0 ? (idx % page.cols) * (page.tileW + page.gap) : 0
	y: page && idx >= 0 ? Math.floor(idx / page.cols) * (page.tileH + page.gap) : 0
	width: page ? page.tileW : 100
	height: page ? page.tileH : 80

	signal tapped()
	signal leftClicked()
	signal rightClicked()
	signal moveClicked(int dir)
	signal editClicked()

	onMoveClicked: function(dir) { if (page) page.moveTile(key, dir) }
	onEditClicked: if (page) page.editKey = key

	radius: 18
	clip: true
	opacity: editing ? (hiddenTile ? 0.4 : 1) : (dim ? 0.5 : 1)
	color: active && !editing ? Qt.tint(PluginPalette.color_background_secondary, Qt.alpha("#F3A43B", 0.45))
	                          : PluginPalette.color_background_secondary
	border.width: editing ? 2 : (active ? 2 : 1)
	border.color: editing ? "#3C8DFF" : (active ? "#F3A43B" : Qt.alpha(PluginPalette.color_font_secondary, 0.25))

	Rectangle {
		visible: tile.fill >= 0 && !tile.editing
		anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
		height: parent.height * Math.max(0, Math.min(1, tile.fill))
		color: Qt.alpha(tile.fillColor, 0.4)
	}

	MouseArea {
		anchors.fill: parent
		enabled: tile.editing || (tile.tappable && !tile.dim)
		onClicked: tile.editing ? tile.editClicked() : tile.tapped()
	}

	PluginIconImage {
		x: 14
		y: 12
		width: 26
		height: 26
		source: tile.icon
		tint: tile.active && !tile.editing ? PluginIconImage.Text : PluginIconImage.SecondaryText
	}

	Column {
		anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 14 }
		spacing: 2

		PluginLabel {
			width: parent.width
			text: tile.value
			fontSize: PluginPalette.font_size_large
			color: tile.warn ? PluginPalette.color_critical : PluginPalette.color_font_primary
			elide: Text.ElideRight
		}
		PluginLabel {
			width: parent.width
			text: tile.shownName
			fontSize: PluginPalette.font_size_medium
			color: PluginPalette.color_font_primary
			elide: Text.ElideRight
		}
		PluginLabel {
			width: parent.width
			//% "hidden"
			text: tile.editing && tile.hiddenTile ? qsTrId("soc_edit_hidden") : tile.sub
			visible: text.length > 0
			fontSize: PluginPalette.font_size_small
			color: tile.editing && tile.hiddenTile ? "#3C8DFF" : PluginPalette.color_font_secondary
			elide: Text.ElideRight
		}
	}

	Row {
		visible: tile.editing || tile.leftText.length > 0
		anchors { right: parent.right; top: parent.top; margins: 10 }
		spacing: 8

		Repeater {
			model: tile.editing ? [ { t: "‹", l: true }, { t: "›", l: false } ]
			                    : [ { t: tile.leftText, l: true }, { t: tile.rightText, l: false } ]
			delegate: Rectangle {
				required property var modelData
				width: 40
				height: 40
				radius: 20
				color: tile.editing ? Qt.alpha("#3C8DFF", btn.pressed ? 0.6 : 0.3)
				                    : Qt.alpha(PluginPalette.color_font_primary, btn.pressed ? 0.3 : 0.12)
				PluginLabel {
					anchors.centerIn: parent
					text: parent.modelData.t
					fontSize: PluginPalette.font_size_large
					color: PluginPalette.color_font_primary
				}
				MouseArea {
					id: btn
					anchors.fill: parent
					enabled: tile.editing || !tile.dim
					onClicked: tile.editing ? tile.moveClicked(parent.modelData.l ? -1 : 1)
					                        : (parent.modelData.l ? tile.leftClicked() : tile.rightClicked())
				}
			}
		}
	}
}
