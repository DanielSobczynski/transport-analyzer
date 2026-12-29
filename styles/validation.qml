<?xml version='1.0' encoding='utf-8'?>
<qgis version="3.34.0" styleCategories="Symbology">
  <renderer-v2 type="categorizedSymbol" attr="review" symbollevels="0" enableorderby="0">
    <categories>
      <category value="unreached" label="Unreached within horizon" symbol="0" render="true" type="string" />
      <category value="review_neighbour" label="Reached cell near a flagged edge" symbol="1" render="true" type="string" />
      <category value="other" label="Other reached cells" symbol="2" render="true" type="string" />
      </categories>
    <symbols>
      <symbol type="fill" name="0" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="96,89,126,150" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="1" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="230,115,39,235" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      <symbol type="fill" name="2" alpha="1" clip_to_extent="1">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="173,192,202,45" type="QString" />
            <Option name="style" value="solid" type="QString" />
            <Option name="outline_style" value="no" type="QString" />
          </Option>
        </layer>
      </symbol>
      </symbols>
  </renderer-v2>
</qgis>