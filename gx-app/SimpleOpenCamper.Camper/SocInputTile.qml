/*
** Simple Open Camper – GX-App: Kachel fuer einen Eingang/Melder (/GenericInput/<id>, nur Anzeige).
*/

import QtQuick
import Victron.GuiPlugins

SocTile {
	id: t

	property string inUid
	readonly property string group: grp.valid ? String(grp.value) : ""
	readonly property int type: typ.valid ? Number(typ.value) : 0
	readonly property bool fault: !val.valid || (sts.valid && Number(sts.value) === 1)

	PluginDataItem { id: nm;  uid: t.inUid + "/Settings/CustomName" }
	PluginDataItem { id: grp; uid: t.inUid + "/Settings/Group" }
	PluginDataItem { id: typ; uid: t.inUid + "/Settings/Type" }
	PluginDataItem { id: sts; uid: t.inUid + "/Status" }
	PluginDataItem { id: val; uid: t.inUid + "/Value" }
	PluginDataItem { id: lbl; uid: t.inUid + "/Settings/Labels" }
	PluginDataItem { id: un;  uid: t.inUid + "/Settings/Unit" }
	PluginDataItem { id: dc;  uid: t.inUid + "/Settings/Decimals" }
	PluginDataItem { id: mn;  uid: t.inUid + "/Settings/RangeMin" }
	PluginDataItem { id: mx;  uid: t.inUid + "/Settings/RangeMax" }

	function word(s) {
		// Woerter mit "/" uebersetzt der GX selbst – hier die haeufigsten
		const w = { "/on": PluginWords.on, "/off": PluginWords.off, "/yes": PluginWords.yes, "/no": PluginWords.no }
		//% "open"
		if (s === "/open") return qsTrId("soc_tile_open")
		//% "closed"
		if (s === "/closed") return qsTrId("soc_tile_closed")
		//% "alarm"
		if (s === "/alarm") return qsTrId("soc_tile_alarm")
		//% "OK"
		if (s === "/ok") return qsTrId("soc_tile_ok")
		return w[s] !== undefined ? w[s] : String(s).replace(/^\//, "")
	}

	tileName: nm.valid && String(nm.value).length ? String(nm.value) : inUid.split("/").pop()
	icon: type === 3 ? PluginIcons.temperature : (String(tileName).toLowerCase().indexOf("feucht") >= 0 ? PluginIcons.humidity : Qt.resolvedUrl("icon_bell.svg"))
	// diskret: 0 = Ruhe, alles andere = auffaellig (Tuer offen, Alarm …)
	active: type === 0 && val.valid && Number(val.value) !== 0
	warn: fault
	fill: type === 2 && val.valid && mx.valid && mn.valid && Number(mx.value) > Number(mn.value)
			? (Number(val.value) - Number(mn.value)) / (Number(mx.value) - Number(mn.value)) : -1
	value: {
		if (fault) return PluginWords.unknown
		const v = val.value
		if (type === 0 && lbl.valid && lbl.value[Number(v)] !== undefined) return word(lbl.value[Number(v)])
		const d = dc.valid ? Number(dc.value) : 1
		if (type === 3) return Number(v).toFixed(d) + " °C"
		return Number(v).toFixed(d) + (un.valid && String(un.value).length ? " " + un.value : "")
	}
}
