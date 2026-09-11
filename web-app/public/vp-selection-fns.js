// Implements vantage-point filtering and data-availability controls in query forms.
function clearSelectedOptions(id) {
    let element = document.getElementById(id);
    for (let i = 0; i < element.length; i++) {
	element.options[i].selected = false;
    }
}

function findSelectedVPs() {
    let output = document.getElementById("output");
    let candidate_vps = new Map();  // vp => count
    let selected_criteria = new Map();  // criteria => selected VP count
    let criteria_count = 0;

    for (let category of ["continent", "country", "orgtype"]) {
	let some_selected = false;
	let element = document.getElementById(category);
	for (let i = 0; i < element.length; i++) {
	    if (element.options[i].selected) {
		some_selected = true;
		let k = element.options[i].value;
		selected_criteria.set(k, 0);
		for (let vp of vp_selections.get(category).get(k)) {
		    incrMap(candidate_vps, vp);
		}
	    }
	}

	if (some_selected) {
	    criteria_count++;
	}
    }

    let selected_vps = [];
    if (criteria_count == 0) {
	selected_vps = vp_names;
    } else {
	for (let [vp, match_count] of candidate_vps.entries()) {
	    if (match_count == criteria_count) {
		selected_vps.push(vp);
	    }
	}
	selected_vps.sort();
    }

    let details = [];
    details.push(`Selected ${selected_vps.length} VPs.`);

    if (selected_vps.length > 0) {
	details.push("");

	let selected_criteria_names = new Map();

	for (let vp of selected_vps) {
	    for (let category of ["continent", "country", "orgtype"]) {
		let value = vp_details.get(vp)[category];
		if (selected_criteria.has(value)) {
		    let name = name_maps[category].get(value) ?? value;
		    incrMap(selected_criteria_names, name);
		}
	    }
	}

	for (let [criteria, vp_count] of selected_criteria_names.entries()) {
	    details.push(`${vp_count} selected in ${criteria}`);
	}
    }

    output.innerHTML = details.join("<br/>");
    return selected_vps;
}

function showDataAvail() {
    let selected_vps = findSelectedVPs();
    if (selected_vps.length == 0) {
	let elem = document.getElementById("data_avail");
	elem.style.visibility = "hidden";
	return;
    }

    let data_avail = new Map();  // date => count
    for (let vp of selected_vps) {
	for (let range of vp_data_avail[vp] ?? []) {
	    let [start_date, end_date] = range;
	    for (let d = start_date; d <= end_date; d = incrDate(d)) {
		incrMap(data_avail, d);
	    }
	}
    }

    console.log(data_avail);
    let data_points = [];
    for (let [yyyymm, count] of data_avail) {
	let yyyy = yyyymm.substring(0, 4);
	let mm = Number(yyyymm.substring(4, 6));
	let date = new Date(yyyy, mm - 1);
	data_points.push({x: date.getTime(), y: count});
    }
    data_points.sort();
    console.log(data_points);

    let chart = Chart.getChart("data_avail_canvas");
    if (chart !== undefined) {
	chart.data.datasets[0].data = data_points;
	chart.update('none');
    } else {
	chart = createChart(data_points);
    }

    let elem = document.getElementById("data_avail");
    elem.style.visibility = "visible";

    /*
      if (chart !== undefined) {
      console.log("found existing chart");
      chart.destroy();
      }

      chart = createChart(data_points);
    */
}

function createChart(data_points) {
    let config = {
	type: 'bar',
	data: {
	    datasets: [{
		label: 'Vantage Points with Data',
		backgroundColor: 'rgb(255, 99, 132)',
		borderColor: 'rgb(255, 99, 132)',
		data: data_points
	    }]
	},
	options: {
            scales: {
		x: {
                    type: 'time',
                    time: {
			unit: 'month'
                    }
		},
		y: {
		    ticks: {
			precision: 0
		    }
		}
            }
	}
    };

    let chart = new Chart(document.getElementById('data_avail_canvas'),
			  config);
    return chart;
}

function onChartRangeChange(id) {
    let chart = Chart.getChart("data_avail_canvas");
    if (chart === undefined) {
	return;
    }

    let selection = document.getElementById(id);
    let year = selection.options[selection.selectedIndex].text;
    console.log(id + ": " + year);
    let endpoint = (id === "min_year" ? "min" : "max");
    let month = (id === "min_year" ? 0 : 11);
    chart.options.scales.x[endpoint] = new Date(year, month).getTime();
    chart.update();      
}

function incrDate(d) {  // YYYYMM
    let year = Number(d.substring(0, 4));
    let month = Number(d.substring(4, 6));
    if (month == 12) {
	month = 1;
	year += 1;
    } else {
	month += 1;
    }
    return String(year) + String(month).padStart(2, '0');
}

function incrMap(m, k) {
    let n = (m.get(k) ?? 0) + 1;
    m.set(k, n);
    return n;
}
