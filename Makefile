.PHONY: all data notebook clean

all: data notebook

data:
	python src/generate_data.py

notebook:
	python src/build_notebook.py

clean:
	rm -f data/shopflow.db
