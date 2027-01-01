# Nanoleaf panels

- Source: https://nanoleaf.atlassian.net/wiki/spaces/nlapid/pages/2789310530/Nanoleaf+Light+Panels+Open+API+Documentation (version 8 of 8 July 2026, sections 3.2.6.1 and 3.2.6.2)
- License: none given. Nothing of it is copied here but the bytes of its examples.
- Covers: both versions of External Control over UDP, and animData, the text of an effect over HTTP
- Checked by: the examples of the document, in `test_the_simulator_reads_the_examples_of_the_document`
- Leaves out: the HTTP request that starts External Control, and the colors between two frames

The document asks for no more than ten frames a second. It says that the white LED is ignored, and it doesn't say what the panels do with a wrong length or an unknown panel. This simulator refuses both.
