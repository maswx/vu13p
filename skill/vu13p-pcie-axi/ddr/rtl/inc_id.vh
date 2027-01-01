// SPDX-License-Identifier: MIT
// Local synchronous DMA FIFO sequence utilities. ID_WIDTH is supplied by
// the including module. Each binary bit is the parity of a Gray prefix.
function automatic [ID_WIDTH-1:0] g2b(input [ID_WIDTH-1:0] gray_word);
    integer bit_number;
    for (bit_number = 0; bit_number < ID_WIDTH; bit_number = bit_number + 1)
        g2b[bit_number] = ^(gray_word >> bit_number);
endfunction

function automatic [ID_WIDTH-1:0] inc_id(input [ID_WIDTH-1:0] current_gray);
    reg [ID_WIDTH-1:0] successor;
    begin
        successor = g2b(current_gray) + 1'b1;
        inc_id = successor ^ (successor >> 1);
    end
endfunction
