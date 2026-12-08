overlay_name := resizer
VIVADO ?= vivado

.PHONY: all block_design bitstream check_timing clean distclean

hls = ../../ip/resize/resize/impl/ip/component.xml

all: check_timing
	@echo "Built $(overlay_name) successfully!"

$(hls):
	$(MAKE) -C ../../ip

block_design: $(hls)
	$(VIVADO) -mode batch -source $(overlay_name).tcl -notrace

bitstream: block_design
	$(VIVADO) -mode batch -source build_bitstream.tcl -notrace

check_timing: bitstream
	$(VIVADO) -mode batch -source check_$(overlay_name).tcl -notrace

clean:
	rm -rf $(overlay_name) *.jou *.log NA .Xil

distclean: clean
	rm -f $(overlay_name).bit $(overlay_name).hwh
