/*
** Simple Open Camper – GX-App (Beta): Seite "Camper" in der Navigationsleiste des GX.
** Reiter oben: "Tanks & Akku", "Klima" und je Gruppe vom Panel ein eigener Reiter (z. B. Heizung, Licht, Wasser,
** Alarm, E-Block, Melder – so wie die Gruppen am Panel heissen). Darunter Kacheln im S.O.C.-Stil.
** Gezeigt wird nur, was der Treiber SimpleOpenCamperGX (soc-gx) anlegt (ProductName "Simple Open Camper").
** Werte und Schalten laufen ueber dessen D-Bus-Dienste – die App selbst schickt nichts ans Panel.
** Lizenz: PolyForm Noncommercial 1.0.0 (wie Simple Open Camper).
*/

import QtQuick
import Victron.GuiPlugins

PluginPage {
	id: root

	readonly property string socProduct: "Simple Open Camper"
	readonly property bool portrait: PluginPalette.orientation === Qt.PortraitOrientation
	property string tab: "tanks"
	property var groups: []      // Gruppennamen aller Schalter/Melder, sortiert

	function noteGroup(g) {
		if (!g || groups.indexOf(g) >= 0) return
		const n = groups.concat([g])
		n.sort()
		groups = n
	}

	//% "Camper"
	title: qsTrId("soc_camper_title")
	focusPolicy: Qt.NoFocus

	// ---- Reiter
	Flickable {
		id: tabs

		anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
		height: 44
		contentWidth: tabRow.width
		flickableDirection: Flickable.HorizontalFlick
		clip: true

		Row {
			id: tabRow
			spacing: 8

			Repeater {
				//% "Tanks & battery"
				model: [ { k: "tanks", t: qsTrId("soc_tab_tanks") },
				         //% "Climate"
				         { k: "klima", t: qsTrId("soc_tab_climate") } ]
						.concat(root.groups.map(function(g) { return { k: "g:" + g, t: g } }))
				delegate: Rectangle {
					required property var modelData
					readonly property bool sel: root.tab === modelData.k
					height: 40
					width: tabLabel.implicitWidth + 32
					radius: 20
					color: sel ? "#F3A43B" : PluginPalette.color_background_secondary
					border.width: 1
					border.color: sel ? "#F3A43B" : Qt.alpha(PluginPalette.color_font_secondary, 0.3)
					PluginLabel {
						id: tabLabel
						anchors.centerIn: parent
						text: parent.modelData.t
						fontSize: PluginPalette.font_size_medium
						color: parent.sel ? "#1E1206" : PluginPalette.color_font_primary
					}
					MouseArea {
						anchors.fill: parent
						onClicked: root.tab = parent.modelData.k
					}
				}
			}
		}
	}

	// ---- Kacheln
	Flickable {
		id: area

		readonly property int cols: root.portrait ? 2 : 4
		readonly property real tileW: (width - (cols - 1) * flow.spacing) / cols
		// Kachelhoehe: hoechstens 0,82 x Breite, im Querformat aber so, dass zwei Reihen ganz auf die Seite
		// passen (wie im Victron-Beispiel); mehr Reihen werden gescrollt (Balken rechts).
		readonly property real tileH: Math.max(110, Math.min(Math.round(tileW * 0.82),
		                                       root.portrait ? 9999 : Math.floor((height - flow.spacing) / 2)))

		anchors { left: parent.left; right: parent.right; top: tabs.bottom; bottom: parent.bottom; margins: 12 }
		contentHeight: flow.height
		flickableDirection: Flickable.VerticalFlick
		clip: true

		Flow {
			id: flow
			width: area.width
			spacing: 10

			// Tanks und Akkus
			Repeater {
				model: PluginDeviceModel { serviceTypes: ["tank", "battery"] }
				delegate: SocTile {
					id: tk
					required property string serviceUid
					required property string serviceType
					required property string name

					PluginDataItem { id: tkProd;  uid: tk.serviceUid + "/ProductName" }
					PluginDataItem { id: tkConn;  uid: tk.serviceUid + "/Connected" }
					PluginDataItem { id: tkLevel; uid: tk.serviceUid + "/Level" }
					PluginDataItem { id: tkRem;   uid: tk.serviceUid + "/Remaining" }
					PluginDataItem { id: tkFluid; uid: tk.serviceUid + "/FluidType" }
					PluginDataItem { id: tkSoc;   uid: tk.serviceUid + "/Soc" }
					PluginDataItem { id: tkV;     uid: tk.serviceUid + "/Dc/0/Voltage" }
					PluginDataItem { id: tkP;     uid: tk.serviceUid + "/Dc/0/Power" }

					readonly property bool isTank: serviceType === "tank"
					readonly property real pct: isTank ? (tkLevel.valid ? Number(tkLevel.value) : NaN)
					                                   : (tkSoc.valid ? Number(tkSoc.value) : NaN)
					readonly property int fluid: tkFluid.valid ? Number(tkFluid.value) : 0

					visible: root.tab === "tanks" && tkProd.valid && tkProd.value === root.socProduct
					width: area.tileW
					height: area.tileH
					tileName: tk.name
					dim: tkConn.valid && Number(tkConn.value) === 0
					icon: isTank ? (fluid === 8 ? Qt.resolvedUrl("icon_flame.svg") : Qt.resolvedUrl("icon_drop.svg")) : PluginIcons.battery
					value: isNaN(pct) ? "--" : pct.toFixed(0) + " %"
					warn: !isNaN(pct) && pct < 15 && !(isTank && (fluid === 2 || fluid === 5))
					fill: isNaN(pct) ? 0 : pct / 100
					// Frischwasser blau, Abwasser grau, Schwarzwasser braun, Gas Bernstein, Kraftstoff rot, Akku gruen
					fillColor: !isTank ? (pct < 15 ? "#FF6A5C" : "#5BD38A")
					         : fluid === 2 ? "#8D97A2" : fluid === 5 ? "#8A6A4A" : fluid === 8 ? "#DD7B1F"
					         : (fluid === 0 || fluid === 6 || fluid === 7) ? "#FF6A5C" : "#3C8DFF"
					sub: isTank ? (tkRem.valid ? (Number(tkRem.value) * 1000).toFixed(0) + " l" : "")
					            : (tkV.valid ? Number(tkV.value).toFixed(2) + " V" : "") + (tkP.valid ? " · " + Number(tkP.value).toFixed(0) + " W" : "")
				}
			}

			// Temperaturen
			Repeater {
				model: PluginDeviceModel { serviceTypes: ["temperature"] }
				delegate: SocTile {
					id: tp
					required property string serviceUid
					required property string name

					PluginDataItem { id: tpProd; uid: tp.serviceUid + "/ProductName" }
					PluginDataItem { id: tpConn; uid: tp.serviceUid + "/Connected" }
					PluginDataItem { id: tpT;    uid: tp.serviceUid + "/Temperature" }
					PluginDataItem { id: tpH;    uid: tp.serviceUid + "/Humidity" }

					visible: root.tab === "klima" && tpProd.valid && tpProd.value === root.socProduct
					width: area.tileW
					height: area.tileH
					tileName: tp.name
					dim: tpConn.valid && Number(tpConn.value) === 0
					icon: PluginIcons.temperature
					value: tpT.valid ? Number(tpT.value).toFixed(1) + " °C" : "--"
					sub: tpH.valid ? Number(tpH.value).toFixed(0) + " % rF" : ""
				}
			}

			// Schalter/Regler je Panel (innerer Repeater legt seine Kacheln direkt in den Flow)
			Repeater {
				model: PluginDeviceModel { serviceTypes: ["switch"] }
				delegate: Repeater {
					id: swRep
					required property string serviceUid
					property var prod: PluginDataItem { uid: swRep.serviceUid + "/ProductName" }
					property var outs: PluginDataPathModel { uid: swRep.serviceUid + "/SwitchableOutput" }
					visible: false
					model: prod.valid && prod.value === root.socProduct ? outs : 0
					delegate: SocOutputTile {
						required property string childUid
						outUid: childUid
						visible: type > 0 && root.tab === "g:" + group
						width: area.tileW
						height: area.tileH
						onGroupChanged: root.noteGroup(group)
						Component.onCompleted: root.noteGroup(group)
					}
				}
			}

			// Eingaenge/Melder je Panel
			Repeater {
				model: PluginDeviceModel { serviceTypes: ["switch"] }
				delegate: Repeater {
					id: inRep
					required property string serviceUid
					property var prod: PluginDataItem { uid: inRep.serviceUid + "/ProductName" }
					property var ins: PluginDataPathModel { uid: inRep.serviceUid + "/GenericInput" }
					visible: false
					model: prod.valid && prod.value === root.socProduct ? ins : 0
					delegate: SocInputTile {
						required property string childUid
						inUid: childUid
						visible: root.tab === "g:" + group
						width: area.tileW
						height: area.tileH
						onGroupChanged: root.noteGroup(group)
						Component.onCompleted: root.noteGroup(group)
					}
				}
			}
		}

		// Scrollbalken, nur wenn nicht alles auf die Seite passt
		Rectangle {
			parent: area
			x: area.width - width
			y: area.visibleArea.yPosition * area.height
			width: 4
			height: Math.max(24, area.visibleArea.heightRatio * area.height)
			radius: 2
			color: "#F3A43B"
			opacity: 0.7
			visible: area.contentHeight > area.height + 1
		}

		PluginLabel {
			anchors.centerIn: parent
			width: parent.width - 40
			visible: flow.childrenRect.height < 10
			horizontalAlignment: Text.AlignHCenter
			wrapMode: Text.WordWrap
			//% "Devices of your Simple Open Camper panels. Nothing shown? Is the SimpleOpenCamperGX driver installed and the panel connected to this GX?"
			text: qsTrId("soc_camper_header")
			color: PluginPalette.color_font_secondary
		}
	}
}
