/*
** Simple Open Camper – GX-App: Kachel fuer einen Schalter/Regler (/SwitchableOutput/<id>).
** Typen wie im Treiber: 1 Schalter (Tippen schaltet), 2 Dimmer (Tippen an/aus, −/+ 10 %), 3 Solltemperatur
** (Tippen an/aus, −/+ Schrittweite), 4 Stufen (Tippen an/aus, −/+), 6 Auswahlliste (‹/› blaettern),
** 7 Schieberegler (−/+). Geschrieben wird nur /State bzw. /Dimming; der Treiber prueft Freigabe und Sperre.
*/

import QtQuick
import Victron.GuiPlugins

SocTile {
	id: t

	property string outUid
	readonly property string group: grp.valid ? String(grp.value) : ""
	readonly property int type: typ.valid ? Number(typ.value) : 0
	readonly property bool on: st.valid && Number(st.value) === 1
	readonly property bool locked: sts.valid && (Number(sts.value) & 0x20) !== 0
	readonly property real lo: type === 4 ? 1 : type === 6 ? 0 : (mn.valid ? Number(mn.value) : (type === 3 ? 5 : 0))
	readonly property real hi: type === 6 ? (lbl.valid ? lbl.value.length - 1 : 0)
			: (mx.valid ? Number(mx.value) : (type === 3 ? 30 : 100))
	readonly property real step: type === 2 ? 10 : (type === 4 || type === 6) ? 1 : (stp.valid ? Number(stp.value) : (type === 3 ? 0.5 : 1))
	readonly property int dec: dc.valid ? Number(dc.value) : (type === 3 ? 1 : 0)
	readonly property string lname: String(tileName).toLowerCase()

	PluginDataItem { id: nm;  uid: t.outUid + "/Settings/CustomName" }
	PluginDataItem { id: grp; uid: t.outUid + "/Settings/Group" }
	PluginDataItem { id: typ; uid: t.outUid + "/Settings/Type" }
	PluginDataItem { id: sts; uid: t.outUid + "/Status" }
	PluginDataItem { id: st;  uid: t.outUid + "/State" }
	PluginDataItem { id: dv;  uid: t.outUid + "/Dimming" }
	PluginDataItem { id: ms;  uid: t.outUid + "/Measurement" }
	PluginDataItem { id: lbl; uid: t.outUid + "/Settings/Labels" }
	PluginDataItem { id: un;  uid: t.outUid + "/Settings/Unit" }
	PluginDataItem { id: mn;  uid: t.outUid + "/Settings/DimmingMin" }
	PluginDataItem { id: mx;  uid: t.outUid + "/Settings/DimmingMax" }
	PluginDataItem { id: stp; uid: t.outUid + "/Settings/StepSize" }
	PluginDataItem { id: dc;  uid: t.outUid + "/Settings/Decimals" }

	function fmt(v, d) { return Number(v).toFixed(d) }
	function nudge(dir) {
		if (locked || !dv.valid) return
		let v = Number(dv.value) + dir * step
		if (type === 6) {                         // Auswahlliste: rundherum blaettern
			const n = hi + 1
			v = ((Math.round(v) % n) + n) % n
		} else {
			v = Math.max(lo, Math.min(hi, v))
		}
		dv.setValue(v)
	}

	tileName: nm.valid && String(nm.value).length ? String(nm.value) : outUid.split("/").pop()
	dim: locked
	active: on && type !== 6 && type !== 7
	tappable: type >= 1 && type <= 4 && st.valid
	onTapped: st.setValue(on ? 0 : 1)
	leftText: type >= 2 ? (type === 6 ? "‹" : "−") : ""
	rightText: type === 6 ? "›" : "+"
	onLeftClicked: nudge(-1)
	onRightClicked: nudge(1)
	fill: type === 2 && on && dv.valid ? Number(dv.value) / 100 : -1
	fillColor: "#F3A43B"

	icon: type === 3 || lname.indexOf("heiz") >= 0 || lname.indexOf("warmwasser") >= 0 ? Qt.resolvedUrl("icon_flame.svg")
		: (lname.indexOf("licht") >= 0 || lname.indexOf("light") >= 0 || lname.indexOf("lampe") >= 0 || type === 2) ? Qt.resolvedUrl("icon_bulb.svg")
		: (lname.indexOf("lüft") >= 0 || lname.indexOf("fan") >= 0) ? Qt.resolvedUrl("icon_fan.svg")
		: (lname.indexOf("pumpe") >= 0 || lname.indexOf("wasser") >= 0 || lname.indexOf("pump") >= 0) ? Qt.resolvedUrl("icon_drop.svg")
		: (lname.indexOf("alarm") >= 0) ? PluginIcons.alarm
		: Qt.resolvedUrl("icon_power.svg")

	value: {
		if (type === 1) return on ? PluginWords.on : PluginWords.off
		if (type === 2) return on && dv.valid ? fmt(dv.value, 0) + " %" : PluginWords.off
		if (type === 3) return dv.valid ? fmt(dv.value, dec) + " °C" : "--"
		//% "Level %1"
		if (type === 4) return on && dv.valid ? qsTrId("soc_switches_level").arg(fmt(dv.value, 0)) : PluginWords.off
		if (type === 6) return dv.valid && lbl.valid && lbl.value[Number(dv.value)] !== undefined
				? String(lbl.value[Number(dv.value)]) : "--"
		if (type === 7) return dv.valid ? fmt(dv.value, dec) + (un.valid && String(un.value).length ? " " + un.value : "") : "--"
		return ""
	}
	sub: {
		//% "locked"
		if (locked) return qsTrId("soc_switches_locked")
		//% "now %1 °C"
		if (type === 3) return (on ? "" : PluginWords.off + " · ") + (ms.valid ? qsTrId("soc_tile_now").arg(fmt(ms.value, 1)) : "")
		return ""
	}
}
