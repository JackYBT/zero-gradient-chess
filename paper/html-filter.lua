-- HTML output: number sections only; paragraph headings stay unnumbered.
function Header(header)
  if header.level >= 4 then
    header.classes:insert("unnumbered")
  end
  return header
end
