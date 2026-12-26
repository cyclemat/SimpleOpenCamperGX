/*
** Simple Open Camper – GX-App: eine Kachel im S.O.C.-Stil (wie am Panel): Symbol oben links, grosser Wert, Name,
** graue Unterzeile; Fuellstand als farbiger Hintergrund von unten; eingeschaltet = Bernstein; nicht erreichbar oder
** gesperrt = 50 % Deckkraft. Optional zwei Knoepfe oben rechts (−/+ bzw. ‹/›), damit Wert und Name die volle Breite haben.
*/

import QtQuick
import Victron.GuiPlugins

Rectangle {
	id: tile

	property url icon
	property string value
	property string tileName
	property string sub
	property real fill: -1              // 0..1 = Fuellstand von unten, < 0 = keiner
	property color fillColor: "#3C8DFF"
	property bool active: false         // eingeschaltet
	property bool dim: false            // nicht erreichbar / gesperrt
	property bool warn: false           // Wert in Rot
	property bool tappable: false
	property string leftText: ""        // Knoepfe; leer = keiner
	property string rightText: ""

	signal tapped()
	signal leftClicked()
	signal rightClicked()

	radius: 18
	clip: true
	opacity: dim ? 0.5 : 1
	color: active ? Qt.tint(PluginPalette.color_background_secondary, Qt.alpha("#F3A43B", 0.45))
	              : PluginPalette.color_background_secondary
	border.width: active ? 2 : 1
	border.color: active ? "#F3A43B" : Qt.alpha(PluginPalette.color_font_secondary, 0.25)

	Rectangle {
		visible: tile.fill >= 0
		anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
		height: parent.height * Math.max(0, Math.min(1, tile.fill))
		color: Qt.alpha(tile.fillColor, 0.4)
	}

	MouseArea {
		anchors.fill: parent
		enabled: tile.tappable && !tile.dim
		onClicked: tile.tapped()
	}

	PluginIconImage {
		x: 14
		y: 12
		width: 26
		height: 26
		source: tile.icon
		tint: tile.active ? PluginIconImage.Text : PluginIconImage.SecondaryText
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
			text: tile.tileName
			fontSize: PluginPalette.font_size_medium
			color: PluginPalette.color_font_primary
			elide: Text.ElideRight
		}
		PluginLabel {
			width: parent.width
			visible: text.length > 0
			text: tile.sub
			fontSize: PluginPalette.font_size_small
			color: PluginPalette.color_font_secondary
			elide: Text.ElideRight
		}
	}

	Row {
		visible: tile.leftText.length > 0
		anchors { right: parent.right; top: parent.top; margins: 10 }
		spacing: 8

		Repeater {
			model: [ { t: tile.leftText, l: true }, { t: tile.rightText, l: false } ]
			delegate: Rectangle {
				required property var modelData
				width: 40
				height: 40
				radius: 20
				color: Qt.alpha(PluginPalette.color_font_primary, btn.pressed ? 0.3 : 0.12)
				PluginLabel {
					anchors.centerIn: parent
					text: parent.modelData.t
					fontSize: PluginPalette.font_size_large
					color: PluginPalette.color_font_primary
				}
				MouseArea {
					id: btn
					anchors.fill: parent
					enabled: !tile.dim
					onClicked: parent.modelData.l ? tile.leftClicked() : tile.rightClicked()
				}
			}
		}
	}
}
