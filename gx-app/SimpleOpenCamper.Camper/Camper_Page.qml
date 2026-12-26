/*
** Simple Open Camper – GX-App (Beta): Seite "Camper" in der Navigationsleiste des GX.
** Reiter oben: "Tanks & Akku", "Klima" und je Gruppe vom Panel ein eigener Reiter (z. B. Heizung, Licht, Wasser,
** Alarm, E-Block, Melder – so wie die Gruppen am Panel heissen). Darunter Kacheln im S.O.C.-Stil.
** Gezeigt wird nur, was der Treiber SimpleOpenCamperGX (soc-gx) anlegt (ProductName "Simple Open Camper").
** Werte und Schalten laufen ueber dessen D-Bus-Dienste – die App selbst schickt nichts ans Panel.
**
** Editor-Modus (Stift oben rechts, Zugangsstufe "Installer"): Kacheln verschieben (‹ ›), in andere oder neue Reiter
** legen, umbenennen, ausblenden; Reiter verschieben, umbenennen, ausblenden. Gespeichert als JSON-Text in
** /Settings/SimpleOpenCamper/Layout (legt der Treiber ab v0.6 an; bleibt am GX, geht nie ans Panel):
**   { "tabs": [Reiter in eigener Reihenfolge], "tn": {Reiter: Name}, "th": {Reiter: 1 = ausgeblendet},
**     "k": { Kachel: { "t": Reiter, "o": Platz, "n": Name, "h": 1 = ausgeblendet } } }
** Reiter: "tanks", "klima", "g:<Gruppe vom Panel>", "c:<eigener Reiter>".
** Kachel: "<Diensttyp>/<Geraetenummer>" (Tank, Akku, Temperatur), "sw/<Nr>/<Kanal>" und "in/<Nr>/<Eingang>".
** Lizenz: PolyForm Noncommercial 1.0.0 (wie Simple Open Camper).
*/

import QtQuick
import Victron.GuiPlugins

PluginPage {
	id: root

	readonly property string socProduct: "Simple Open Camper"
	readonly property bool portrait: PluginPalette.orientation === Qt.PortraitOrientation

	property string wantTab: "tanks"
	property bool edit: false
	property string editKey: ""          // Kachel, deren Einstellungen offen sind
	property string editTab: ""          // Reiter, dessen Einstellungen offen sind

	// angemeldete Kacheln: Schluessel -> { d: Reiter vom Panel, n: Name vom Panel, s: Reihenfolge der Anmeldung }
	property var tiles: ({})
	property int seq: 0
	property int rev: 0                  // zaehlt bei jeder An-/Abmeldung hoch (tiles selbst meldet keine Aenderung)
	property var lay: ({})               // gespeicherte Anordnung

	// Geometrie der Kacheln (von der Kachelflaeche gesetzt)
	readonly property int cols: portrait ? 2 : 4
	readonly property int gap: 10
	readonly property real tileW: (area.width - (cols - 1) * gap) / cols
	// hoechstens 0,82 x Breite, im Querformat aber so, dass zwei Reihen ganz auf die Seite passen
	readonly property real tileH: Math.max(110, Math.min(Math.round(tileW * 0.82),
	                                       portrait ? 9999 : Math.floor((area.height - gap) / 2)))

	//% "Camper"
	title: qsTrId("soc_camper_title")
	focusPolicy: Qt.NoFocus

	PluginDataItem {
		id: layoutItem
		serviceType: "settings"
		path: "/Settings/SimpleOpenCamper/Layout"
		onValueChanged: root.lay = root.parseLay(value)
	}
	Component.onCompleted: lay = parseLay(layoutItem.value)

	// ---- Anordnung lesen
	function parseLay(v) {
		let o = {}
		try { if (v !== undefined && v !== null && String(v).length) o = JSON.parse(String(v)) } catch (e) { o = {} }
		if (!o || typeof o !== "object") o = {}
		if (!o.k || typeof o.k !== "object") o.k = {}
		if (!o.tn || typeof o.tn !== "object") o.tn = {}
		if (!o.th || typeof o.th !== "object") o.th = {}
		if (!Array.isArray(o.tabs)) o.tabs = []
		return o
	}
	function opt(k) { return (lay.k && lay.k[k]) || {} }
	function tabOf(k) { return opt(k).t || (tiles[k] ? tiles[k].d : "") }
	function isHidden(k) { return !!opt(k).h }
	function ord(k) { const o = opt(k).o; return o !== undefined ? o : 10000 }
	function defTabName(t) {
		//% "Tanks & battery"
		if (t === "tanks") return qsTrId("soc_tab_tanks")
		//% "Climate"
		if (t === "klima") return qsTrId("soc_tab_climate")
		return t.substring(2)
	}
	function tabName(t) { return (lay.tn && lay.tn[t]) || defTabName(t) }
	function tabHidden(t) { return !!(lay.th && lay.th[t]) }

	// ---- Kacheln an-/abmelden (SocTile ruft das selbst auf)
	// sk = Sortierschluessel ab Werk (Zahlen darin werden natuerlich sortiert: h2 vor h10)
	function reg(k, d, n, sk) {
		const old = tiles[k]
		sk = String(sk || n).toLowerCase().replace(/\d+/g, function(m) { return m.padStart(8, "0") })
		tiles[k] = { d: d, n: n, sk: sk, s: old ? old.s : seq++ }
		if (!old || old.d !== d || old.n !== n || old.sk !== sk) rev++
	}
	function unreg(k) {
		if (tiles[k] !== undefined) { delete tiles[k]; rev++ }
	}

	function keysOf(t) {
		const ks = []
		for (const k in tiles) {
			if (tabOf(k) === t && (edit || !isHidden(k))) ks.push(k)
		}
		ks.sort(function(a, b) {
			return ord(a) - ord(b) || (tiles[a].sk < tiles[b].sk ? -1 : tiles[a].sk > tiles[b].sk ? 1 : 0)
		})
		return ks
	}
	function computeTabs() {
		const cnt = {}, vis = {}
		for (const k in tiles) {
			const t = tabOf(k)
			cnt[t] = (cnt[t] || 0) + 1
			if (!isHidden(k)) vis[t] = (vis[t] || 0) + 1
		}
		const order = []
		const add = function(t) { if (order.indexOf(t) < 0) order.push(t) }
		lay.tabs.forEach(function(t) { if (cnt[t] || (edit && t.indexOf("c:") === 0)) add(t) })
		;["tanks", "klima"].forEach(function(t) { if (cnt[t]) add(t) })
		Object.keys(cnt).sort().forEach(add)
		let r = order.map(function(t) { return { k: t, t: tabName(t), h: tabHidden(t), n: vis[t] || 0 } })
		if (!edit) r = r.filter(function(x) { return !x.h && x.n > 0 })
		return r
	}

	readonly property var tabList: { rev; lay; edit; return computeTabs() }
	readonly property string curTab: {
		for (let i = 0; i < tabList.length; i++) if (tabList[i].k === wantTab) return wantTab
		return tabList.length ? tabList[0].k : ""
	}
	readonly property var curKeys: { rev; lay; edit; return keysOf(curTab) }

	// ---- Anordnung aendern und speichern
	function copyLay() { return parseLay(JSON.stringify(lay)) }
	function save(n) {
		for (const k in n.k) {
			const o = n.k[k]
			for (const f in o) if (o[f] === undefined || o[f] === "" || o[f] === 0 && f === "h") delete o[f]
			if (Object.keys(o).length === 0) delete n.k[k]
		}
		// eigene Reiter ohne Kachel fallen weg
		const used = {}
		for (const k in n.k) if (n.k[k].t) used[n.k[k].t] = true
		const gone = function(t) { return t.indexOf("c:") === 0 && !used[t] }
		n.tabs = n.tabs.filter(function(t) { return !gone(t) })
		for (const t in n.tn) if (!n.tn[t] || gone(t)) delete n.tn[t]
		for (const t in n.th) if (!n.th[t] || gone(t)) delete n.th[t]
		lay = n
		if (layoutItem.valid) layoutItem.setValue(JSON.stringify(n))
	}
	function entry(n, k) { if (!n.k[k]) n.k[k] = {}; return n.k[k] }

	function moveTile(k, dir) {
		const ks = keysOf(curTab)
		const i = ks.indexOf(k), j = i + dir
		if (i < 0 || j < 0 || j >= ks.length) return
		ks[i] = ks[j]; ks[j] = k
		const n = copyLay()
		ks.forEach(function(kk, p) { entry(n, kk).o = p })
		save(n)
	}
	function setTileTab(k, t) {
		if (!tiles[k] || !t) return
		if (tabOf(k) !== t) {
			const n = copyLay(), e = entry(n, k)
			if (t === tiles[k].d) delete e.t; else e.t = t
			const ks = keysOf(t).filter(function(x) { return x !== k })
			ks.forEach(function(kk, p) { entry(n, kk).o = p })
			e.o = ks.length                         // im neuen Reiter hinten anstellen
			if (t.indexOf("c:") === 0 && n.tabs.indexOf(t) < 0) {
				// neuer eigener Reiter hinten an die jetzige Reihenfolge
				n.tabs = tabList.map(function(x) { return x.k })
				n.tabs.push(t)
			}
			save(n)
		}
		// erst nach dem Signal schliessen, sonst bleibt die Auswahlseite des GX offen
		Qt.callLater(function() { root.editKey = ""; root.wantTab = t })
	}
	function newTab(k, name) {
		name = String(name).trim()
		if (!name.length) return
		for (let i = 0; i < tabList.length; i++) {
			if (tabList[i].t === name) { setTileTab(k, tabList[i].k); return }   // gibt es schon
		}
		setTileTab(k, "c:" + name)
	}
	function setTileName(k, name) {
		if (!tiles[k]) return
		name = String(name).trim()
		const n = copyLay(), e = entry(n, k)
		if (!name.length || name === tiles[k].n) delete e.n; else e.n = name
		if (e.n === opt(k).n) return
		save(n)
	}
	function toggleTileHidden(k) {
		const n = copyLay(), e = entry(n, k)
		if (e.h) delete e.h; else e.h = 1
		save(n)
	}
	function resetTile(k) {
		pend = null
		pendTimer.stop()
		const n = copyLay()
		delete n.k[k]
		save(n)
		editKey = ""
	}
	function moveTab(dir) {
		const ks = tabList.map(function(x) { return x.k })
		const i = ks.indexOf(curTab), j = i + dir
		if (i < 0 || j < 0 || j >= ks.length) return
		ks[i] = ks[j]; ks[j] = curTab
		const n = copyLay()
		n.tabs = ks
		save(n)
	}
	function setTabName(t, name) {
		name = String(name).trim()
		const n = copyLay()
		if (!name.length || name === defTabName(t)) delete n.tn[t]; else n.tn[t] = name
		if ((n.tn[t] || "") === (lay.tn[t] || "")) return
		save(n)
	}
	function toggleTabHidden(t) {
		const n = copyLay()
		if (n.th[t]) delete n.th[t]; else n.th[t] = 1
		save(n)
	}
	function resetTab(t) {
		pend = null
		pendTimer.stop()
		const n = copyLay()
		delete n.tn[t]
		delete n.th[t]
		save(n)
		editTab = ""
	}

	// Namen erst 1,2 s nach dem letzten Tastendruck speichern (das Textfeld meldet jeden Buchstaben; jedes
	// Speichern schreibt die Einstellungen des GX in den Flash) – beim Schliessen des Dialogs sofort
	property var pend: null
	Timer { id: pendTimer; interval: 1200; onTriggered: root.flushPend() }
	function queueName(f, k, v) {
		pend = { f: f, k: k, v: v }
		pendTimer.restart()
	}
	function flushPend() {
		pendTimer.stop()
		if (!pend) return
		const p = pend
		pend = null
		if (p.f === "tile") setTileName(p.k, p.v); else setTabName(p.k, p.v)
	}
	function closeDialog() {
		flushPend()
		editKey = ""
		editTab = ""
	}

	// Zugangsstufe pruefen (Installer), bevor der Editor aufgeht; zeigt sonst den Hinweis des GX
	PluginListButton {
		id: gate
		width: 0
		height: 0
		opacity: 0
		writeAccessLevel: PluginAccessLevel.Installer
	}

	PluginConfirmationDialog {
		id: resetAll
		//% "Reset layout?"
		title: qsTrId("soc_edit_reset_all_q")
		//% "Tabs and tiles go back to the order, names and groups of the panel."
		description: qsTrId("soc_edit_reset_all_desc")
		onAccepted: root.save(root.parseLay(""))
	}

	// ---- Reiter + Stift
	Item {
		id: topBar
		anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
		height: 44

		Flickable {
			id: tabs
			anchors { left: parent.left; right: editBtn.visible ? editBtn.left : parent.right; rightMargin: 8 }
			height: parent.height
			contentWidth: tabRow.width
			flickableDirection: Flickable.HorizontalFlick
			clip: true

			Row {
				id: tabRow
				spacing: 8

				Repeater {
					model: root.tabList
					delegate: Rectangle {
						required property var modelData
						readonly property bool sel: root.curTab === modelData.k
						height: 40
						width: tabLabel.implicitWidth + 32
						radius: 20
						opacity: modelData.h ? 0.45 : 1
						color: sel ? (root.edit ? "#3C8DFF" : "#F3A43B") : PluginPalette.color_background_secondary
						border.width: 1
						border.color: sel ? (root.edit ? "#3C8DFF" : "#F3A43B") : Qt.alpha(PluginPalette.color_font_secondary, 0.3)
						PluginLabel {
							id: tabLabel
							anchors.centerIn: parent
							text: parent.modelData.t
							fontSize: PluginPalette.font_size_medium
							color: parent.sel ? (root.edit ? "#FFFFFF" : "#1E1206") : PluginPalette.color_font_primary
						}
						MouseArea {
							anchors.fill: parent
							onClicked: root.wantTab = parent.modelData.k
						}
						// gewaehlten Reiter in den sichtbaren Bereich der Leiste holen
						function reveal() {
							if (!sel) return
							if (x < tabs.contentX) tabs.contentX = x
							else if (x + width > tabs.contentX + tabs.width) tabs.contentX = Math.max(0, x + width - tabs.width)
						}
						onSelChanged: Qt.callLater(reveal)
						onXChanged: if (sel) Qt.callLater(reveal)
						Component.onCompleted: Qt.callLater(reveal)
					}
				}
			}
		}

		// Stift = Bearbeiten, im Editor "Fertig"; nur mit Treiber ab v0.6 (sonst fehlt die Ablage)
		Rectangle {
			id: editBtn
			visible: layoutItem.valid
			anchors { right: parent.right; verticalCenter: parent.verticalCenter }
			height: 40
			width: root.edit ? doneLabel.implicitWidth + 32 : 40
			radius: 20
			color: root.edit ? "#3C8DFF" : Qt.alpha(PluginPalette.color_font_primary, editMa.pressed ? 0.3 : 0.12)
			PluginIconImage {
				visible: !root.edit
				anchors.centerIn: parent
				width: 22
				height: 22
				source: Qt.resolvedUrl("icon_edit.svg")
				tint: PluginIconImage.Text
			}
			PluginLabel {
				id: doneLabel
				visible: root.edit
				anchors.centerIn: parent
				//% "Done"
				text: qsTrId("soc_edit_done")
				fontSize: PluginPalette.font_size_medium
				color: "#FFFFFF"
			}
			MouseArea {
				id: editMa
				anchors.fill: parent
				onClicked: {
					if (root.edit) {
						root.closeDialog()
						root.edit = false
					} else if (gate.checkWriteAccessLevel()) {
						root.edit = true
					}
				}
			}
		}
	}

	// ---- Werkzeugleiste im Editor (gilt fuer den gewaehlten Reiter)
	Row {
		id: tools
		visible: root.edit
		anchors { left: parent.left; right: parent.right; top: topBar.bottom; leftMargin: 12; rightMargin: 12; topMargin: 4 }
		height: visible ? 40 : 0
		spacing: 8

		Repeater {
			model: [
				{ a: "l", t: "‹" },
				{ a: "r", t: "›" },
				//% "Tab settings"
				{ a: "e", t: "✎ " + qsTrId("soc_edit_tab_settings") },
				//% "Reset all"
				{ a: "x", t: "↺ " + qsTrId("soc_edit_reset_all") }
			]
			delegate: Rectangle {
				required property var modelData
				height: 36
				width: Math.max(44, tl.implicitWidth + 28)
				radius: 18
				color: Qt.alpha("#3C8DFF", tma.pressed ? 0.6 : 0.25)
				PluginLabel {
					id: tl
					anchors.centerIn: parent
					text: parent.modelData.t
					fontSize: PluginPalette.font_size_medium
					color: PluginPalette.color_font_primary
				}
				MouseArea {
					id: tma
					anchors.fill: parent
					onClicked: {
						const a = parent.modelData.a
						if (a === "l") root.moveTab(-1)
						else if (a === "r") root.moveTab(1)
						else if (a === "e") root.editTab = root.curTab
						else resetAll.open()
					}
				}
			}
		}

		PluginLabel {
			anchors.verticalCenter: parent.verticalCenter
			width: Math.max(0, tools.width - x)
			//% "‹ › moves a tile, tap opens its settings"
			text: qsTrId("soc_edit_hint")
			fontSize: PluginPalette.font_size_small
			color: PluginPalette.color_font_secondary
			elide: Text.ElideRight
		}
	}

	// ---- Kacheln
	Flickable {
		id: area

		anchors { left: parent.left; right: parent.right; top: tools.bottom; bottom: parent.bottom; margins: 12 }
		contentHeight: grid.height
		flickableDirection: Flickable.VerticalFlick
		clip: true

		Item {
			id: grid
			width: area.width
			height: Math.max(0, Math.ceil(root.curKeys.length / root.cols) * (root.tileH + root.gap) - root.gap)

			// Tanks und Akkus
			Repeater {
				model: PluginDeviceModel { serviceTypes: ["tank", "battery"] }
				delegate: SocTile {
					id: tk
					required property string serviceUid
					required property string serviceType
					required property int deviceInstance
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

					page: root
					key: tkProd.valid && tkProd.value === root.socProduct ? serviceType + "/" + deviceInstance : ""
					defTab: "tanks"
					sortKey: (isTank ? "0 " : "1 ") + tk.name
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
					required property int deviceInstance
					required property string name

					PluginDataItem { id: tpProd; uid: tp.serviceUid + "/ProductName" }
					PluginDataItem { id: tpConn; uid: tp.serviceUid + "/Connected" }
					PluginDataItem { id: tpT;    uid: tp.serviceUid + "/Temperature" }
					PluginDataItem { id: tpH;    uid: tp.serviceUid + "/Humidity" }

					page: root
					key: tpProd.valid && tpProd.value === root.socProduct ? "temperature/" + deviceInstance : ""
					defTab: "klima"
					tileName: tp.name
					dim: tpConn.valid && Number(tpConn.value) === 0
					icon: PluginIcons.temperature
					value: tpT.valid ? Number(tpT.value).toFixed(1) + " °C" : "--"
					sub: tpH.valid ? Number(tpH.value).toFixed(0) + " % rF" : ""
				}
			}

			// Schalter/Regler je Panel (innerer Repeater legt seine Kacheln direkt ins Raster)
			Repeater {
				model: PluginDeviceModel { serviceTypes: ["switch"] }
				delegate: Repeater {
					id: swRep
					required property string serviceUid
					required property int deviceInstance
					property var prod: PluginDataItem { uid: swRep.serviceUid + "/ProductName" }
					property var outs: PluginDataPathModel { uid: swRep.serviceUid + "/SwitchableOutput" }
					model: prod.valid && prod.value === root.socProduct ? outs : 0
					delegate: SocOutputTile {
						required property string childUid
						required property string childName
						outUid: childUid
						page: root
						key: type > 0 && group.length ? "sw/" + swRep.deviceInstance + "/" + childName : ""
						defTab: "g:" + group
						sortKey: "0 " + swRep.deviceInstance + " " + childName
					}
				}
			}

			// Eingaenge/Melder je Panel
			Repeater {
				model: PluginDeviceModel { serviceTypes: ["switch"] }
				delegate: Repeater {
					id: inRep
					required property string serviceUid
					required property int deviceInstance
					property var prod: PluginDataItem { uid: inRep.serviceUid + "/ProductName" }
					property var ins: PluginDataPathModel { uid: inRep.serviceUid + "/GenericInput" }
					model: prod.valid && prod.value === root.socProduct ? ins : 0
					delegate: SocInputTile {
						required property string childUid
						required property string childName
						inUid: childUid
						page: root
						key: group.length ? "in/" + inRep.deviceInstance + "/" + childName : ""
						defTab: "g:" + group
						sortKey: "1 " + inRep.deviceInstance + " " + childName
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
			parent: area
			anchors.centerIn: parent
			width: parent.width - 40
			visible: root.curKeys.length === 0
			horizontalAlignment: Text.AlignHCenter
			wrapMode: Text.WordWrap
			//% "Devices of your Simple Open Camper panels. Nothing shown? Is the SimpleOpenCamperGX driver installed and the panel connected to this GX?"
			text: qsTrId("soc_camper_header")
			color: PluginPalette.color_font_secondary
		}
	}

	// ---- Einstellungen einer Kachel bzw. eines Reiters (ueber der Seite)
	Rectangle {
		anchors.fill: parent
		visible: root.editKey.length > 0 || root.editTab.length > 0
		color: Qt.alpha("#000000", 0.6)
		z: 10

		MouseArea { anchors.fill: parent }        // nichts darunter antippen

		Rectangle {
			id: card
			anchors.centerIn: parent
			width: Math.min(parent.width - 24, 640)
			height: parent.height - 24
			radius: 16
			color: PluginPalette.color_background_page
			border.width: 1
			border.color: Qt.alpha(PluginPalette.color_font_secondary, 0.3)

			PluginLabel {
				id: cardTitle
				anchors { left: parent.left; right: closeBtn.left; verticalCenter: closeBtn.verticalCenter; leftMargin: 18 }
				text: root.editKey.length ? (root.opt(root.editKey).n || (root.tiles[root.editKey] ? root.tiles[root.editKey].n : ""))
				                          : root.tabName(root.editTab)
				fontSize: PluginPalette.font_size_large
				color: PluginPalette.color_font_primary
				elide: Text.ElideRight
			}
			Rectangle {
				id: closeBtn
				anchors { right: parent.right; top: parent.top; margins: 10 }
				height: 40
				width: closeLabel.implicitWidth + 32
				radius: 20
				color: "#3C8DFF"
				PluginLabel {
					id: closeLabel
					anchors.centerIn: parent
					text: qsTrId("soc_edit_done")
					fontSize: PluginPalette.font_size_medium
					color: "#FFFFFF"
				}
				MouseArea {
					anchors.fill: parent
					onClicked: root.closeDialog()
				}
			}

			Item {
				anchors { left: parent.left; right: parent.right; top: closeBtn.bottom; bottom: parent.bottom; topMargin: 6; bottomMargin: 6 }
				Loader {
					anchors.fill: parent
					active: root.editKey.length > 0
					sourceComponent: tileEditor
				}
				Loader {
					anchors.fill: parent
					active: root.editTab.length > 0 && root.editKey.length === 0
					sourceComponent: tabEditor
				}
			}
		}
	}

	Component {
		id: tileEditor
		PluginItemListView {
			PluginListTextField {
				//% "Name on the GX"
				text: qsTrId("soc_edit_name")
				placeholderText: root.tiles[root.editKey] ? root.tiles[root.editKey].n : ""
				secondaryText: root.opt(root.editKey).n || ""
				maximumLength: 40
				onSecondaryTextChanged: root.queueName("tile", root.editKey, secondaryText)
			}
			PluginListRadioButtonGroup {
				//% "Tab"
				text: qsTrId("soc_edit_tab")
				optionModel: root.tabList.map(function(x, i) { return { display: x.t, value: i } })
				currentIndex: {
					const t = root.tabOf(root.editKey)
					for (let i = 0; i < root.tabList.length; i++) if (root.tabList[i].k === t) return i
					return -1
				}
				onOptionClicked: function(index) { root.setTileTab(root.editKey, root.tabList[index].k) }
			}
			PluginListTextField {
				id: newTabField
				//% "New tab"
				text: qsTrId("soc_edit_newtab")
				//% "Enter a name"
				placeholderText: qsTrId("soc_edit_newtab_ph")
				maximumLength: 32
			}
			PluginListButton {
				//% "Move into the new tab"
				text: qsTrId("soc_edit_newtab_go")
				//% "Create"
				secondaryText: qsTrId("soc_edit_newtab_btn")
				interactive: newTabField.secondaryText.trim().length > 0
				onClicked: { root.flushPend(); root.newTab(root.editKey, newTabField.secondaryText) }
			}
			PluginListSwitch {
				//% "Hide"
				text: qsTrId("soc_edit_hide")
				checked: root.isHidden(root.editKey)
				onClicked: root.toggleTileHidden(root.editKey)
			}
			PluginListButton {
				//% "Name, tab and position as on the panel"
				text: qsTrId("soc_edit_reset_tile")
				//% "Reset"
				secondaryText: qsTrId("soc_edit_reset")
				onClicked: root.resetTile(root.editKey)
			}
		}
	}

	Component {
		id: tabEditor
		PluginItemListView {
			PluginListTextField {
				//% "Tab name"
				text: qsTrId("soc_edit_tab_name")
				placeholderText: root.defTabName(root.editTab)
				secondaryText: root.lay.tn[root.editTab] || ""
				maximumLength: 32
				onSecondaryTextChanged: root.queueName("tab", root.editTab, secondaryText)
			}
			PluginListSwitch {
				//% "Hide tab"
				text: qsTrId("soc_edit_tab_hide")
				checked: root.tabHidden(root.editTab)
				onClicked: root.toggleTabHidden(root.editTab)
			}
			PluginListButton {
				//% "Name and hiding as on the panel"
				text: qsTrId("soc_edit_reset_tab")
				secondaryText: qsTrId("soc_edit_reset")
				onClicked: root.resetTab(root.editTab)
			}
		}
	}
}
