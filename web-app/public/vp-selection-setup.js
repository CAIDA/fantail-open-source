// Builds browser-side lookup tables for vantage-point selection and metadata.
// Process cctlds.js

var continent_to_name = new Map();
continent_to_name.set("af", "Africa");
continent_to_name.set("as", "Asia");
continent_to_name.set("eu", "Europe");
continent_to_name.set("na", "North America");
continent_to_name.set("sa", "South America");
continent_to_name.set("oc", "Oceania");
continent_to_name.set("an", "Antarctica");

var country_to_name = new Map();
var country_to_continent = new Map();

for (let mapping of iso3166_cctlds) {
    let country = mapping["code"].toLowerCase();
    let country_name = mapping["name"];
    let continent = mapping["continent_code"].toLowerCase();
    country_to_name.set(country, country_name);
    country_to_continent.set(country, continent);
}

var name_maps = {
    country: country_to_name,
    continent: continent_to_name,
    orgtype: new Map()
};

// Process vp-data.js

var vp_names = [];
var vp_details = new Map();  // vp => {continent:,country:,orgtype:}

var vp_selections = new Map();
vp_selections.set("continent", new Map());
vp_selections.set("country", new Map());
vp_selections.set("orgtype", new Map());

// Fill out vp_names, vp_details, and vp_selections.
for (let details of vp_data) {
    let vp = details["vp"];
    vp_names.push(vp);

    let country = vp.slice(-2)
    details["country"] = country
    details["continent"] = country_to_continent.get(country)
    vp_details.set(vp, details);

    for (let k of ["continent", "country", "orgtype"]) {
        let v = details[k];
	let category = vp_selections.get(k);
        let vps = category.get(v);
        if (vps === undefined) {
            vps = [];
            category.set(v, vps);
        }
        vps.push(vp);
    }
}
vp_names.sort();

// Populate VP <selection> elements.
for (let k of ["continent", "country", "orgtype"]) {
    let selection_elem = document.getElementById(k);
    let category = vp_selections.get(k);
    let entries = Array.from(category.entries()).map(([code, vps]) => {
	let name = name_maps[k].get(code) || code;
	return [name, code, vps];
    });
    entries.sort();

    for (let [name, code, vps] of entries) {
	let option = document.createElement("option");
	option.setAttribute("value", code);
	option.innerHTML = `${name} (${vps.length})`;
	selection_elem.appendChild(option);
    }
}

// Populate <selection> elements for changing plot date range.
let min_elem = document.getElementById("min_year");
let max_elem = document.getElementById("max_year");

let start_date = Number(data_import_start_date.substring(0, 4));
let end_date = Number(data_import_end_date.substring(0, 4));
for (let d = start_date; d <= end_date; d++) {
    for (let elem of [min_elem, max_elem]) {
	let option = document.createElement("option");
	option.innerHTML = String(d);
	elem.appendChild(option);

	if (d == end_date && elem === max_elem) {
	    option.setAttribute("selected", "selected");
	}
    }
}

let note_elem = document.getElementById("import_date_range");
note_elem.innerHTML = `<b>Data available from ${data_import_start_date} to ${data_import_end_date}.</b>`;
