// Implements the legacy browser-side target selector for prefixes, ASNs, and countries.
const AS2PREFIX_API_BASE_URL = (globalThis.AS2PREFIX_API_BASE_URL || '/as2prefix').replace(/\/$/, '')

const as2prefixUrl = (path) => `${AS2PREFIX_API_BASE_URL}${path}`

// main component, with tabs
function TargetTabs() {
  const [activeTab, setActiveTab] = React.useState('Destination'); // Default tab
  
  const handleTabClick = (event, tab) => {
    // Prevent the default behavior (like form submission or link navigation)
    event.preventDefault(); 
    setActiveTab(tab);
  };
  
  const tabList = [
    {
      name: "Destination",
      methodId:"dest",
      content: <> 
         <span style={{fontSize: '80%', display: 'block'}} className="dest"><b>dest (destination)</b> &#8212; Searches for traceroutes with the target addresses/prefixes as the destination.</span>

        <TabContent />
        <span className="help-text">
          The destination is the IP address that the packets are attempting to reach; in most cases the destination does not respond. This includes traceroutes regardless of whether the destination responded. <br />
          For example, using  <b>8.0.0.0/13</b> as the <b>Target Address/Prefix</b>, which belongs to Level 3, would return a set of traceroutes to a part of Level 3’s address space.
        </span>
      </>
    },
    {
      name: "Address",
      methodId:"addr",
      content: <> 
       <span style={{fontSize: '80%' }} className="addr"><b>addr (address)</b> &#8212; Searches for traceroutes with the target addresses/prefixes as the destination or hop. <br/></span>

       <TabContent />
        <span className="help-text">
          In a traceroute, a hop is a single responding IP address in the path.<br />
          For example: <pre style={{marginTop: '0.5rem', marginBottom: '0.2rem', marginLeft: '0.5rem'}}>Target Address/Prefix   10.0.0.0/8,172.16.0.0/12,192.168.0.0/16</pre>
          <span style={{marginTop: '0.5rem'}}>Searches for traceroutes with RFC1918 private addresses as hops.</span>
        </span>  
      </>
    },
    {
      name: "Neighbor",
      methodId:"neigh",
      content: <> 
       <span className="neigh" style={{fontSize: '80%'}}>
        <b>neigh (neighbor)</b> &#8212; Searches for traceroutes with the target addresses/prefixes as the destination or hop <b>and</b> also contains the second target addresses/prefixes as a destination or hop. 
      </span>

      <TabContent tabName="Neighbor" />

      <span className="help-text">
        The order that the target or second target in the returned traceroute does not matter, nor the proximity they have to each other in the trace. This will return any traces that have at least one IP address from both target and second target. <br />
        Using this method requires both fields <b>Target Address/Prefix </b> and  <b>Second Target Addresses/Prefixes </b> <br />
        A single target address/prefix from the set of target addresses/prefixes will be present in each returned trace. <br/>

        For example: <pre> <b>Target</b> address/Prefix: <b>4.0.0.0/9</b> <br /> <b>Second Target</b> Addresses/Prefixes (used by neigh method): <b>206.126.236.0/22</b></pre>
      </span>
      </>
    }
  ]

  const renderContent = () => {
    const content = tabList.find(tab => tab.name === activeTab)
    return content.content
  };

  return (
    <div className="">
      <div className="tab">
        {
          tabList.map((tab) => {
            let isActive = activeTab === tab.name
            return <button
              className={isActive ? 'tab active' : 'tab'}
              onClick={(e) => handleTabClick(e, tab.name)}
              key={tab.name}
            >
              <input checked={isActive ?? "checked"} onChange={(e) => handleTabClick(e, tab.name)} name='method' id={tab.methodId} value={tab.methodId}  type='radio'/>
              {tab.name}
            </button>
          })
        }
      </div>
      <div className="content">
        {renderContent()}
      </div>
    </div>
  ); 
}

// renders the tab content for each tab
function TabContent({tabName}) {
  const [selectedValue, setSelectedValue] =  React.useState("prefix")
  const [targetValue, setTargetValue] = React.useState("")

  const options = [
    { value: "prefix", label: "add Prefixes" },
    { value: "asnCountry", label: "add Prefixes by ASN Name or Country" }
  ];

  return (
   <div style={{marginTop: '1rem'}}>
     <select
      style={{fontSize: '1rem'}}
      value={selectedValue}
      onChange={(e) => setSelectedValue(e.target.value)}
      >
      {options.map((option) => (
        <option key={option.value} value={option.value}>
        {option.label}
      </option>
      ))}
    </select>
    {/* Show inputs depending on the selection of the drop down menu */}
    {
      selectedValue === 'prefix' && <div style={{marginTop: '1rem', marginLeft: '1rem'}}>
        <label htmlFor='target'>Target Address/Prefix:</label>
        <input id='target' placeholder='192.0.2.1,192.168.0.0/16' type='text'
            name='target' 
            size='70' 
            maxLength='320' 
            value={targetValue}
            onChange={(e) => setTargetValue(e.target.value)}
        />
        {
          tabName === "Neighbor" && <div style={{marginTop: '4px'}}>
            <label  htmlFor='target2'> Second Target Addresses/Prefixes:</label>
            <input id='target2' placeholder='192.0.2.1,192.168.0.0/16' type='text' name='target2' size='70' maxLength='320' />
          </div>
        }
      
      </div>
    }
    {
      selectedValue === 'asnCountry' && <div style={{marginTop: '1rem', marginLeft: '1rem'}}>
        <InputBox setTargetValue title="Target Address/Prefix:" targetId="target"/>
        {
          tabName === "Neighbor" && <div>
             <InputBox title="Second Target Addresses/Prefixes:" targetId="target"/>
            </div>
        }
       
      </div>
    }
   </div>
    );
}

// Define an InputBox component
function InputBox({setTargetValue, title, targetId}) {
    const [searchTerm, setSearchTerm] = React.useState("");
    const [suggestions, setSuggestions] = React.useState([]);
    const [filters, setFilters] = React.useState([]);
    const [currFilters, setCurrFilters] = React.useState([]);
    const [currPrefixes, setCurrPrefixes] = React.useState([]);
    const [prefixCount, setPrefixCount] = React.useState(0);
    const [prefixError, setPrefixError] = React.useState('No filters selected');
    const [openBox, setOpenBox] = React.useState(false);

    const maxPrefixes = 50; // max number of accepted prefixes

    const inputRef = React.useRef(null);
    const suggestionBoxRef = React.useRef(null);

    // helper function to update the URL params correctly for API calls
    const getURLParams = (f) => {
      const params = {
        asn: [],
        country: []
      };

      f.forEach(item => {
        if (item.type === "asn" || item.type === "country") {
          params[item.type].push(item.id);
        }
      });
      
      const urlParams = Object.keys(params)
        .filter(type => params[type].length > 0)
        .map(type => `${type}=${params[type].join(",")}`)
        .join("&").replace("asn", "asns").replace("country", "countries");
      
        return urlParams
    }

    // updates the suggestions when the searchterm changes
    React.useEffect(() => {
      if (searchTerm.trim() === '') {
        setSuggestions([]);
      } else {
        fetchSuggestions(searchTerm)
      }
    },[searchTerm])

    // update the urlParams when the filters are updated
    React.useEffect(() => {
      if (currFilters.length > 0) {
        fetchCount(filters);
      } else {
        setCurrPrefixes([])
        setPrefixCount(0)
      }
    },[currFilters])

    // handles input box styling as user interacts with it
    React.useEffect(() => {
      const handleFocus = () => {
        suggestionBoxRef.current.style.display = 'block';
      };
  
      const handleBlur = () => {
        // Delay hiding the suggestion box to allow click event to register
        setTimeout(() => {
          suggestionBoxRef.current.style.display = 'none';
        }, 100);
      };
  
      const handleMouseDown = (e) => {
        // Prevent the input from losing focus when clicking inside the suggestion box
        e.preventDefault();
      };
  
      const inputElement = inputRef.current;
      const suggestionBoxElement = suggestionBoxRef.current;
  
      inputElement.addEventListener('focus', handleFocus);
      inputElement.addEventListener('blur', handleBlur);
      suggestionBoxElement.addEventListener('mousedown', handleMouseDown);
  
      return () => {
        inputElement.removeEventListener('focus', handleFocus);
        inputElement.removeEventListener('blur', handleBlur);
        suggestionBoxElement.removeEventListener('mousedown', handleMouseDown);
      };
    }, []);

    // helper function to fetch matched count of prefixes
    const fetchCount = async (f) => {
      const cleanFilters = getURLParams(f);
      if (f.length === 0) {
        setPrefixCount(0)
        return
      }
      let pageSize = 1
      try {
        // build URL for the suggestions filters
        const url = as2prefixUrl(`/prefixes?pageSize=${pageSize}&${cleanFilters}`)
        // fetch the data with the correct URL
        const response = await fetch(url);
        const data = await response.json();
        setPrefixCount(data.totalCount)
        if (data.totalCount > maxPrefixes) {
          setPrefixError(`Cannot use more than ${maxPrefixes} prefixes. Please continue to condense your prefixes.`)
        } else {
          setPrefixError('')
        }
      } catch (error) {
        console.error('Error fetching prefix count:', error);
      }

    }
    
    // helper function to fetch ALL prefixes
    const fetchPrefixes = async (event) => {
      event.preventDefault(); 
      if (filters.length === 0) {
        setCurrFilters([]);
        setCurrPrefixes([]);
        setOpenBox(false)
        return
      }
     
      if (filters === currFilters) {
        setOpenBox(false)
        setPrefixError("Current prefixes are already using these filters.")
        return
      }

      setOpenBox(false)
      
      const cleanFilters = getURLParams(filters)
      let allPrefixes = [];
      let pageNext = true;
      let pageSize = 1000;
      let page = 0; 
      
      try {
        while (pageNext) {
          let url = as2prefixUrl(`/prefixes?pageSize=${pageSize}&pageNumber=${page}&${cleanFilters}`)
          const response = await fetch(url);
          const data = await response.json();
    
          if (data && data.data) {
            const cleanedData = data.data.map((pre) => pre.prefix);
            allPrefixes = [...allPrefixes, ...cleanedData];
          }
          
          pageNext = data?.pageNext ?? false;
          page++;
        }

        setCurrPrefixes(allPrefixes);
        // setTargetValue(allPrefixes)
        setCurrFilters(filters);
      } catch (error) {
        console.error('Error fetching prefixes:', error);
      }
      
      
    };

    // helper function to format numbers
    function formatNumber(num, precision = 2) {
      const map = [
        { suffix: 'T', threshold: 1e12 },
        { suffix: 'B', threshold: 1e9 },
        { suffix: 'M', threshold: 1e6 },
        { suffix: 'K', threshold: 1e3 },
        { suffix: '', threshold: 1 },
      ];

      const found = map.find((x) => Math.abs(num) >= x.threshold);
      if (found) {
        const formatted = (num / found.threshold).toFixed(precision) + found.suffix;
        return formatted;
      }

      return num;
    }

    const fetchSuggestions = async (searchTerm) => {
      try {
        // build URL for the suggestions filters
        const urlParams = getURLParams(filters)
        const url = as2prefixUrl(`/suggestions/${encodeURIComponent(searchTerm)}?pageSize=50&${urlParams}`)
        // fetch the data with the correct URL
        const response = await fetch(url);
        const data = await response.json();
        
        // make sure the suggestions are not duplicated from the filters
        const filterIds = filters.map(filter => filter.id);
        const filteredSuggestions = data?.data?.filter(suggestion => !filterIds.includes(suggestion.id));

        setSuggestions(filteredSuggestions); 
      } catch (error) {
        console.error('Error fetching suggestions:', error);
      }
    };

    const handleChange = (event) => {
      setSearchTerm(event.target.value);
    };

    // add new filter from filter list
    const handleNewFilter = (event, suggestion) => {
      // update filters when new filter is clicked 
      setFilters([...filters, suggestion])
      // reset search term
      setSearchTerm('');
      // set number of prefixes based on new filters
      fetchCount([...filters, suggestion])
    };

    // removing a filter from filter list
    const handleRemoveFilter = (event, id) => {
      event.preventDefault()
      const newFilters = filters.filter(item => item.id !== id);
      
      // update count
      fetchCount(newFilters);
      //update new filters
      setFilters(newFilters);
      


    };

    const handleAddFilters = (event) => {
      event.preventDefault()
      // open popup
      setOpenBox(true)
    }

    // cancels the "add filters" and uses prev filters
    const handleCancel = (event) => {
      event.preventDefault();
      // revert filters back to prev filters
      setFilters(currFilters);
      fetchCount(currFilters);
      setOpenBox(false);
    }

    return (
      <div style={{marginTop: '1rem'}}>
      <div style={{fontSize: '1.1rem'}}>{title}</div>
    
      {/* Pop up box */}
      <div style={{visibility: `${openBox ?  'visible' : 'hidden'}`, 
          position: 'fixed',
          top:'25%',
          zIndex: '1', 
          backgroundColor: 'white', 
          borderStyle: 'solid',
          padding: '1rem'
        }}>
        <div style={{fontSize: '1rem'}}><b>Refine Filters</b></div>
        <div style={{fontSize: '1rem'}}>Get prefixes matching the country and ASN.</div>
        <div style={{marginTop: '1rem'}}>
        <div>
          <div style={{marginTop: '1rem', width: '100%'}}>
            <input 
                placeholder='Search for ASN or Country to filter prefixes'
                type='text' 
                name='filterInput' 
                size='70' 
                maxLength='320' value={searchTerm}  
                onChange={handleChange}
                style={{width: '99%', marginBottom: '3px'}}
                ref={inputRef}
            />
            <div
              ref={suggestionBoxRef}
              style={{ display: 'none', position: 'absolute', backgroundColor: 'white', padding: '0rem 1rem', border: '1px solid #d4d4d4' }}
            >
            {
              suggestions?.map((sug) => {
                let suggestion = { name: sug.name, type: sug.type, id: sug.id, numberPrefixes: sug.numberPrefixes };
                return (
                    <div
                      key={sug.id}
                      role="button"
                      className="suggestion"
                      style={{ display: 'flex', flexDirection: 'column', marginBottom: '3px' }}
                      onClick={(e) => handleNewFilter(e, suggestion)}
                    >
                        <span>{sug.type} {sug.id}</span>
                        <span style={{ fontSize: 'small' }}>{sug.name} ({formatNumber(sug.numberPrefixes)})</span>
                    </div>
                  );
                })
              }
          
             </div>
         </div>
        </div>
        <div style={{height: '6rem', overflowY: 'scroll', borderStyle: 'dotted'}}>
        {
          filters && filters.length > 0   
            ? filters.map((filter) => {
                return <div style={{width: '100%', display: 'flex', justifyContent: 'space-between'}} key={filter.id}> 
                  <span>{filter.type} {filter.id} ({filter.name})</span>
                  <button onClick={(e) => handleRemoveFilter(e, filter.id)}>remove</button>
                </div>
              })
            : <p style={{fontStyle: 'italic', marginTop: '0'}}>no asns or countries selected.</p>
          
        }
        </div>
      </div>
      
      <div style={{marginTop: '1rem',  display: 'flex', justifyContent: 'center'}}>filters match {prefixCount} prefixes </div>
        <div style={{display: 'flex', justifyContent: 'center'}}>
          <button 
            disabled={prefixCount > maxPrefixes || (filters.length === 0 && filters === currFilters ) } 
            onClick={(e) => fetchPrefixes(e)}
            title={prefixError}
          >
            update prefixes
          </button>
          &nbsp;
          <button onClick={(e) => {handleCancel(e)}}>
            cancel
          </button> 
        </div>
        <div style={{textAlign: 'center', fontStyle: 'italic', color: 'grey'}}>
            {prefixError}
        </div>
      </div>

      {/* Matching filters */}
      <div style={{display: 'flex', alignItems: 'baseline', marginBottom: '3px'}}>
        <b style={{marginRight: '6px'}}>Filters: </b>
        {
          // show the filters that are currently active 
          currFilters.length === 0
            ? <div style={{marginRight: '6px', fontStyle: 'italic'}}>no current filters</div>
            : currFilters.map((filter) => {
                  return <div 
                    style={{borderStyle: 'solid', borderRadius: '3rem', width: 'fit-content', padding: '1px 5px', marginRight: '6px'}}
                    key={`${filter.type}:${filter.id}`}title={filter.name}>
                      {filter.type}:{filter.id} ({filter.numberPrefixes})</div>
                })
              
        }
        <button onClick={(event) => handleAddFilters(event)}>edit filters +</button>
      </div>

      <div>
        <div>   
          <div>Matching {prefixCount} prefixes: </div>
          <textarea id={targetId}
            type='text' 
	    name={targetId}
            style={{width: '100%'}}
            placeholder='No Matching Prefixes.'
            size='70' 
            readOnly
            value={currPrefixes.toString()}
          />
      </div>
    </div>
  </div>
    );
  }

  // Render the InputBox component into the DOM
  ReactDOM.render(<TargetTabs />, document.getElementById('target-input'));
