# Builds the FANTAIL API and file-format Markdown guides as standalone HTML.
all: fantail-api.html file-formats.html
clean:
	rm -f fantail-api.html file-formats.html

fantail-api.html: fantail-api.md
	pandoc -s --metadata title="FANTAIL API Client" -f markdown -t html -o fantail-api.html fantail-api.md

file-formats.html: file-formats.md
	pandoc -s --metadata title="FANTAIL File Formats" -f markdown -t html -o file-formats.html file-formats.md
